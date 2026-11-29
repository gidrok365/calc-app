import asyncio
import html
import json
import logging
import os

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from datetime import date

from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from docs import BUYER_FIELDS, buyer, build_contract, build_invoice, delivery_text, grand_total, lines, numbers
from kp import build_kp
from pricing import COL, EXT, FIN, RF, calc, clean, col_name, fmt


def _load_env(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
    """Читает .env рядом с bot.py (KEY=VALUE, # комментарии)."""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

BOT_TOKEN = os.environ["BOT_TOKEN"]
WEBAPP_URL = os.environ["WEBAPP_URL"]  # https://... на index.html
ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])  # куди слати заявки
CONTACT_TEXT = os.environ.get("CONTACT_TEXT", "")  # необов'язково: телефон/контакти в КП

dp = Dispatcher()
LAST_QUOTE: dict[int, str] = {}  # user_id -> текст останнього розрахунку

# ---------- заявки (зберігаються в orders.json, щоб кнопки працювали після перезапуску) ----------
ORDERS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orders.json")


def load_orders() -> dict:
    try:
        with open(ORDERS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


ORDERS: dict[str, dict] = load_orders()


def save_order(o: dict) -> None:
    ORDERS[o["id"]] = o
    tmp = ORDERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ORDERS, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ORDERS_FILE)


def new_order_no() -> tuple[str, int]:
    """Номер заявки за день: 261124-1, 261124-2 ... (n іде в номери договору й рахунку)."""
    day = date.today().strftime("%y%m%d")
    n = 1 + sum(1 for k in ORDERS if k.startswith(day + "-"))
    while f"{day}-{n}" in ORDERS:
        n += 1
    return f"{day}-{n}", n


def make_doc(kind: str, o: dict) -> tuple[bytes, str, str]:
    """-> (pdf, імʼя файлу, підпис)."""
    ctr_no, inv_no = numbers(o)
    total = grand_total(o)
    if kind == "kp":
        b = buyer(o)
        client = {"name": b.get("name", ""), "phone": b.get("phone", ""),
                  "city": b.get("delivery_addr", "") if b["delivery"] == "delivery" else ""}
        pdf = build_kp(o["cfg"], lines(o)[0][2], CONTACT_TEXT, client, "КП-" + o["id"], delivery_text(o))
        return pdf, f"KP-{o['id']}_pobutivka_{o['cfg']['L']}m.pdf", f"Комерційна пропозиція КП-{o['id']}"
    if kind == "inv":
        return build_invoice(o), f"Rahunok-{inv_no}.pdf", f"Рахунок-фактура № {inv_no} — {fmt(total)} грн"
    safe = ctr_no.replace("/", "-")
    return build_contract(o), f"Dogovir-{safe}.pdf", f"Договір № {ctr_no} — {fmt(total)} грн"


# ---------- картка заявки і введення даних покупця ----------

class EditBuyer(StatesGroup):
    value = State()


def card_text(o: dict) -> str:
    b = buyer(o)
    ctr_no, inv_no = numbers(o)
    h = html.escape
    rows = [f"📋 <b>Заявка № {o['id']}</b> · договір №{ctr_no} · рахунок №{inv_no}",
            f"Побутівка {o['cfg']['L']},0 × 2,4 м"]
    for k, (label, _) in BUYER_FIELDS.items():
        if k in ("delivery_addr", "delivery_price") and b["delivery"] != "delivery":
            continue
        if b.get(k):
            rows.append(f"{label}: {h(str(b[k]))}")
    rows.append(f"Доставка: {h(delivery_text(o))}")
    if b.get("budget"):
        rows.append("Бюджетна установа: так")
    rows.append(f"<b>Сума: {fmt(grand_total(o))} грн</b>")
    return "\n".join(rows)


def docs_kb(oid: str) -> InlineKeyboardMarkup:
    B = InlineKeyboardButton
    return InlineKeyboardMarkup(inline_keyboard=[
        [B(text="🧾 Рахунок", callback_data=f"d:inv:{oid}"), B(text="📑 Договір", callback_data=f"d:ctr:{oid}"),
         B(text="📄 КП", callback_data=f"d:kp:{oid}")],
        [B(text="✏️ Дані покупця / доставка", callback_data=f"m:{oid}")],
    ])


def edit_kb(o: dict) -> InlineKeyboardMarkup:
    B, oid, b = InlineKeyboardButton, o["id"], buyer(o)
    keys = [k for k in BUYER_FIELDS if b["delivery"] == "delivery" or k not in ("delivery_addr", "delivery_price")]
    btns = [B(text=("✅ " if b.get(k) else "▫️ ") + BUYER_FIELDS[k][0], callback_data=f"f:{k}:{oid}") for k in keys]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([B(text="🚚 Доставка" if b["delivery"] == "delivery" else "🏠 Самовивіз", callback_data=f"t:delivery:{oid}"),
                 B(text="🏛 Бюджетна: " + ("так" if b.get("budget") else "ні"), callback_data=f"t:budget:{oid}")])
    rows.append([B(text="✔️ Готово", callback_data=f"c:{oid}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def client_kb(oid: str) -> InlineKeyboardMarkup:
    B = InlineKeyboardButton
    return InlineKeyboardMarkup(inline_keyboard=[
        [B(text="🧾 Рахунок", callback_data=f"u:inv:{oid}"), B(text="📑 Договір", callback_data=f"u:ctr:{oid}"),
         B(text="📄 КП", callback_data=f"u:kp:{oid}")],
    ])


def send_kb(kind: str, oid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Надіслати клієнту", callback_data=f"s:{kind}:{oid}")],
    ])


def main_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🏗 Розрахувати побутівку", web_app=WebAppInfo(url=WEBAPP_URL))]],
        resize_keyboard=True,
    )


def after_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📞 Передати номер для зв'язку", request_contact=True)],
            [KeyboardButton(text="🏗 Новий розрахунок", web_app=WebAppInfo(url=WEBAPP_URL))],
        ],
        resize_keyboard=True,
    )


def describe(c: dict, total: int, client: dict) -> str:
    extra = [n for n, on in (("санвузол", c["bath"]), (f"перегородок: {c['p']}", c["p"]), ("лінолеум", c["lino"])) if on]
    lines = [
        f"<b>Побутівка {c['L']},0 × 2,4 м</b>",
        f"Дах: {RF[c['r']].lower()}" + (", металочерепиця" if c["r"] == "hip" or (c["r"] in ("flat", "gable") and c["rm"] == "tile") else ""),
        f"Обшивка: {html.escape(EXT[c['e']])} · Колір: {col_name(c)}",
        f"Всередині: {html.escape(FIN[c['fin']])}",
        f"Вікна: {c['w']}; рами " + ("під дерево (+1 500 грн)" if c["e"] == "siding" and c.get("wc") == "wood" else "білі") + (" · " + ", ".join(extra) if extra else ""),
        f"<b>Вартість: {fmt(total)} грн</b>",
    ]
    cl = " · ".join(html.escape(x) for x in (client["name"], client["phone"], client["city"]) if x)
    if cl:
        lines.insert(1, cl)
    return "\n".join(lines)


def who(m: Message) -> str:
    u = m.from_user
    name = html.escape(u.full_name)
    tag = f" @{u.username}" if u.username else ""
    return f"{name}{tag} (id {u.id})"


@dp.message(CommandStart())
async def start(m: Message, bot: Bot):
    if m.from_user.id != ADMIN_CHAT_ID:
        try:
            await bot.send_message(ADMIN_CHAT_ID, f"👀 Бота відкрив {who(m)} — заявки поки немає")
        except Exception:
            logging.exception("admin notify failed")
    await m.answer(
        "Привіт! Тут можна зібрати побутівку у 3D, вибрати розмір, вікна, колір і опції — "
        "і одразу побачити орієнтовну ціну.",
        reply_markup=main_kb(),
    )


@dp.message(Command("help"))
async def help_(m: Message):
    await m.answer("Натисніть «Розрахувати побутівку», налаштуйте модель і надішліть заявку.", reply_markup=main_kb())


@dp.message(F.web_app_data)
async def got_config(m: Message, bot: Bot):
    try:
        raw = json.loads(m.web_app_data.data)
        cfg = clean(raw)
        total = calc(cfg)
        client = {k: str(raw.get(k, ""))[:80].strip() if isinstance(raw, dict) else "" for k in ("name", "phone", "city")}
        oid, n = new_order_no()
        order = {"id": oid, "n": n, "date": date.today().isoformat(), "cfg": cfg, "total": total, "client": client,
                 "buyer": {}, "user_id": m.from_user.id, "user": m.from_user.full_name,
                 "username": m.from_user.username or ""}
        pdf, fname, _ = await asyncio.to_thread(make_doc, "kp", order)
        save_order(order)
    except Exception:
        logging.exception("bad web_app_data: %r", m.web_app_data.data)
        await m.answer("Не вдалося сформувати пропозицію, спробуйте ще раз.", reply_markup=main_kb())
        return
    text = describe(cfg, total, client)
    LAST_QUOTE[m.from_user.id] = text
    await m.answer_document(
        BufferedInputFile(pdf, filename=fname),
        caption=text + "\n\nКомерційна пропозиція у PDF. Ціна без доставки, остаточну вартість підтверджує менеджер.\n"
                       "Рахунок і договір — кнопками нижче.",
        reply_markup=client_kb(order["id"]),
    )
    await m.answer("Залиште номер — менеджер зв'яжеться з вами.", reply_markup=after_kb())
    await bot.send_document(
        ADMIN_CHAT_ID, BufferedInputFile(pdf, filename=fname),
        caption=f"🆕 Заявка № {order['id']} від {who(m)}\n\n{text}\n\n"
                "Доставка за замовчуванням — самовивіз. Дані покупця для рахунку й договору: «✏️ Дані покупця».",
        reply_markup=docs_kb(order["id"]),
    )


def is_admin(chat_id: int) -> bool:
    return chat_id == ADMIN_CHAT_ID


@dp.callback_query(F.data.regexp(r"^[ds]:(kp|inv|ctr):"))
async def on_doc(q: CallbackQuery, bot: Bot):
    if not q.message or not is_admin(q.message.chat.id):
        await q.answer("Недоступно", show_alert=True)
        return
    action, kind, oid = q.data.split(":", 2)
    o = ORDERS.get(oid)
    if not o:
        await q.answer("Заявку не знайдено", show_alert=True)
        return
    await q.answer("Формую PDF…")
    try:
        pdf, fname, caption = await asyncio.to_thread(make_doc, kind, o)
    except Exception:
        logging.exception("doc %s %s", kind, oid)
        await bot.send_message(q.message.chat.id, "Не вдалося сформувати документ, див. лог.")
        return
    if action == "d":
        await bot.send_document(q.message.chat.id, BufferedInputFile(pdf, filename=fname),
                                caption=caption, reply_markup=send_kb(kind, oid))
        return
    if not o.get("user_id"):
        await bot.send_message(q.message.chat.id, "У цієї заявки немає чату клієнта — перешліть PDF вручну.")
        return
    try:
        await bot.send_document(o["user_id"], BufferedInputFile(pdf, filename=fname), caption=caption)
    except Exception as e:
        logging.warning("send to client %s: %s", o["user_id"], e)
        await bot.send_message(q.message.chat.id, f"❌ Не вдалося надіслати клієнту (міг заблокувати бота): {html.escape(str(e))}")
        return
    await bot.send_message(q.message.chat.id, f"✅ {html.escape(caption)} — надіслано клієнту {html.escape(o.get('user', ''))}")


DOC_NAMES = {"kp": "КП", "inv": "рахунок", "ctr": "договір"}


@dp.callback_query(F.data.regexp(r"^u:(kp|inv|ctr):"))
async def on_client_doc(q: CallbackQuery, bot: Bot):
    """Клієнт сам бере КП, рахунок або договір по своїй заявці."""
    _, kind, oid = q.data.split(":", 2)
    o = ORDERS.get(oid)
    if not o or o.get("user_id") != q.from_user.id:
        await q.answer("Заявку не знайдено", show_alert=True)
        return
    await q.answer("Формую PDF…")
    try:
        pdf, fname, caption = await asyncio.to_thread(make_doc, kind, o)
    except Exception:
        logging.exception("client doc %s %s", kind, oid)
        await bot.send_message(q.from_user.id, "Не вдалося сформувати документ, спробуйте пізніше.")
        return
    await bot.send_document(q.from_user.id, BufferedInputFile(pdf, filename=fname), caption=caption)
    if not is_admin(q.from_user.id):
        try:
            await bot.send_message(ADMIN_CHAT_ID, f"🔔 {html.escape(o.get('user', ''))} (id {q.from_user.id}) завантажив "
                                   f"{DOC_NAMES[kind]} за заявкою № {oid}", reply_markup=docs_kb(oid))
        except Exception:
            logging.exception("admin notify failed")


# ---------- заявки із сайту-калькулятора (server.js шле їх через unix-сокет) ----------
LEAD_SOCKET = os.environ.get("LEAD_SOCKET", "")  # напр. /var/lib/calcbot/lead.sock; порожньо — вимкнено
LEAD_SOCKET_GID = int(os.environ.get("LEAD_SOCKET_GID", "1000"))  # група, якій можна писати в сокет (node у контейнері)
SITE_BUYER = ("code", "address", "email")  # що клієнт заповнює на сайті крім імені й телефону


async def site_lead(request: web.Request) -> web.Response:
    try:
        raw = await request.json()
        if not isinstance(raw, dict):
            raise ValueError("not an object")
    except Exception:
        return web.json_response({"ok": False, "error": "bad_json"}, status=400)
    bot: Bot = request.app["bot"]

    def s(key, n=200):
        return str(raw.get(key) or "").strip()[:n]

    cfg = clean(raw.get("cfg"))
    total = calc(cfg)
    client = {"name": s("name", 100), "phone": s("phone", 20), "city": s("city", 100)}
    b = {k: s(k) for k in SITE_BUYER if s(k)}
    tg = raw.get("tg") if isinstance(raw.get("tg"), dict) else {}  # користувач Telegram, перевірений у server.js
    uid = tg.get("id") if isinstance(tg.get("id"), int) and tg.get("id") > 0 else None
    tg_name = " ".join(str(tg.get(k) or "") for k in ("first_name", "last_name")).strip()[:100]
    oid, n = new_order_no()
    order = {"id": oid, "n": n, "date": date.today().isoformat(), "cfg": cfg, "total": total, "client": client,
             "buyer": b, "user_id": uid, "user": tg_name or client["name"], "username": str(tg.get("username") or ""),
             "source": "site", "site_no": s("no", 40)}
    with_docs = bool(client["name"] and b.get("code") and b.get("address"))
    kinds = ["kp", "inv", "ctr"] if with_docs else ["kp"]
    try:
        docs = {k: await asyncio.to_thread(make_doc, k, order) for k in kinds}
    except Exception:
        logging.exception("site lead docs")
        return web.json_response({"ok": False, "error": "docs"}, status=500)
    save_order(order)
    text = describe(cfg, total, client)

    sent = False
    if uid:
        try:
            for k in kinds:
                pdf, fname, cap = docs[k]
                await bot.send_document(uid, BufferedInputFile(pdf, filename=fname), caption=cap)
            await bot.send_message(
                uid,
                ("✅ Рахунок і договір сформовано на ваші дані. Перевірте реквізити — якщо щось не так, "
                 "напишіть нам сюди, менеджер виправить.") if with_docs else
                ("Це ваша комерційна пропозиція. Щоб отримати рахунок і договір, заповніть дані покупця "
                 "в калькуляторі й надішліть заявку ще раз."),
                reply_markup=client_kb(oid),
            )
            sent = True
        except Exception as e:  # клієнт ще не писав боту або заблокував його
            logging.warning("site lead: send to client %s: %s", uid, e)

    h = html.escape
    src = (h(tg_name) + (f" @{h(order['username'])}" if order["username"] else "") + f" (id {uid})") if uid else "сайту (не з Telegram)"
    extra = [f"{BUYER_FIELDS[k][0]}: {h(b[k])}" for k in SITE_BUYER if b.get(k)]
    if sent:
        status = "📤 Клієнту надіслано: " + ", ".join(DOC_NAMES[k] for k in kinds)
    elif uid:
        status = "⚠️ Клієнту в Telegram не надіслано — зв'яжіться телефоном."
    else:
        status = "Клієнт не з Telegram — документи йому не надсилались."
    if not with_docs:
        status += "\nДані для рахунку й договору клієнт не заповнив: «✏️ Дані покупця»."
    pdf, fname, _ = docs["kp"]
    await bot.send_document(
        ADMIN_CHAT_ID, BufferedInputFile(pdf, filename=fname),
        caption=(f"🆕 Заявка № {oid} з калькулятора від {src}\n\n{text}\n"
                 + ("\n".join(extra) + "\n" if extra else "") + f"\n{status}")[:1024],
        reply_markup=docs_kb(oid),
    )
    return web.json_response({"ok": True, "id": oid, "docs": with_docs, "sent": sent})


async def start_lead_api(bot: Bot) -> web.AppRunner | None:
    if not LEAD_SOCKET:
        return None
    app = web.Application(client_max_size=256 * 1024)
    app["bot"] = bot
    app.router.add_post("/lead", site_lead)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.UnixSite(runner, LEAD_SOCKET).start()
    os.chmod(LEAD_SOCKET, 0o660)
    try:
        os.chown(LEAD_SOCKET, -1, LEAD_SOCKET_GID)
    except PermissionError:
        pass
    logging.info("site leads on unix:%s", LEAD_SOCKET)
    return runner


@dp.message(Command("orders"))
async def orders_cmd(m: Message):
    if not is_admin(m.chat.id):
        return
    last = sorted(ORDERS.values(), key=lambda o: o["id"], reverse=True)[:10]
    if not last:
        await m.answer("Заявок поки немає.")
        return
    for o in reversed(last):
        await m.answer(card_text(o), reply_markup=docs_kb(o["id"]))


# ---------- редагування даних покупця ----------

def _admin_order(q: CallbackQuery) -> dict | None:
    if not q.message or not is_admin(q.message.chat.id):
        return None
    return ORDERS.get(q.data.rsplit(":", 1)[-1])


@dp.callback_query(F.data.regexp(r"^[mc]:"))
async def on_menu(q: CallbackQuery, state: FSMContext):
    o = _admin_order(q)
    if not o:
        await q.answer("Заявку не знайдено", show_alert=True)
        return
    await state.clear()
    await q.answer()
    if q.data.startswith("m:"):
        await q.message.answer(card_text(o) + "\n\nОберіть, що заповнити:", reply_markup=edit_kb(o))
    else:
        await q.message.answer(card_text(o) + "\n\nЗгенерувати документ:", reply_markup=docs_kb(o["id"]))


@dp.callback_query(F.data.regexp(r"^t:(delivery|budget):"))
async def on_toggle(q: CallbackQuery):
    o = _admin_order(q)
    if not o:
        await q.answer("Заявку не знайдено", show_alert=True)
        return
    b = o.setdefault("buyer", {})
    if q.data.split(":")[1] == "delivery":
        b["delivery"] = "pickup" if buyer(o)["delivery"] == "delivery" else "delivery"
    else:
        b["budget"] = not buyer(o).get("budget")
    save_order(o)
    await q.answer()
    await q.message.edit_text(card_text(o) + "\n\nОберіть, що заповнити:", reply_markup=edit_kb(o))


@dp.callback_query(F.data.regexp(r"^f:\w+:"))
async def on_field(q: CallbackQuery, state: FSMContext):
    o = _admin_order(q)
    _, key, oid = q.data.split(":", 2)
    if not o or key not in BUYER_FIELDS:
        await q.answer("Заявку не знайдено", show_alert=True)
        return
    label, hint = BUYER_FIELDS[key]
    cur = buyer(o).get(key)
    await state.set_state(EditBuyer.value)
    await state.update_data(oid=oid, key=key)
    await q.answer()
    await q.message.answer(
        f"Введіть <b>{label}</b>" + (f" ({html.escape(hint)})" if hint else "") + ".\n"
        + (f"Зараз: <code>{html.escape(str(cur))}</code>\n" if cur else "")
        + "«-» — очистити, /cancel — скасувати.")


@dp.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Скасовано.")


@dp.message(EditBuyer.value, F.text)
async def on_value(m: Message, state: FSMContext):
    data = await state.get_data()
    o = ORDERS.get(data.get("oid"))
    key = data.get("key")
    if not o or not is_admin(m.chat.id):
        await state.clear()
        return
    val = m.text.strip()[:400]
    if val == "-":
        val = ""
    elif key in ("price", "delivery_price"):
        digits = val.replace(" ", "").replace(",00", "").replace(".00", "")
        if not digits.isdigit():
            await m.answer("Потрібне число в гривнях, напр. 15000. Спробуйте ще раз або /cancel.")
            return
        val = int(digits)
    elif key == "date":
        try:
            d, mo, y = (int(x) for x in val.replace("/", ".").replace("-", ".").split("."))
            date(y if y > 100 else 2000 + y, mo, d)
        except ValueError:
            await m.answer("Дата у форматі ДД.ММ.РРРР, напр. 24.11.2026. Спробуйте ще раз або /cancel.")
            return
    b = o.setdefault("buyer", {})
    b[key] = val
    if key in ("delivery_addr", "delivery_price") and val:
        b["delivery"] = "delivery"
    save_order(o)
    await state.clear()
    await m.answer("Збережено.\n\n" + card_text(o) + "\n\nОберіть, що заповнити:", reply_markup=edit_kb(o))


@dp.message(F.contact)
async def got_contact(m: Message, bot: Bot):
    c = m.contact
    last = LAST_QUOTE.get(m.from_user.id, "(розрахунку немає)")
    await bot.send_message(
        ADMIN_CHAT_ID,
        f"📞 Контакт від {who(m)}: <code>{html.escape(c.phone_number)}</code>\n\n{last}",
    )
    await m.answer("Дякуємо! Ми зв'яжемося з вами найближчим часом.", reply_markup=main_kb())


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    runner = await start_lead_api(bot)
    try:
        await dp.start_polling(bot)
    finally:
        if runner:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
