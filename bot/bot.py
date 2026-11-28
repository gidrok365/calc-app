import asyncio
import html
import json
import logging
import os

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

from datetime import date, datetime

from docs import build_contract, build_invoice
from kp import build_kp

from pricing import COL, EXT, FIN, RF, calc, clean, fmt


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
PREPAY = int(os.environ.get("PREPAY", "50"))  # % передоплати в договорі
TERM_DAYS = int(os.environ.get("TERM_DAYS", "14"))  # строк виготовлення, робочих днів
WARRANTY_M = int(os.environ.get("WARRANTY_M", "12"))  # гарантія, місяців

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


def new_id() -> str:
    base = datetime.now().strftime("%y%m%d-%H%M")
    oid, n = base, 1
    while oid in ORDERS:
        n += 1
        oid = f"{base}-{n}"
    return oid


DOCS = {"kp": "📄 КП", "inv": "🧾 Рахунок", "ctr": "📑 Договір"}


def make_doc(kind: str, o: dict) -> tuple[bytes, str, str]:
    """-> (pdf, імʼя файлу, підпис)."""
    cfg, total, client, oid = o["cfg"], o["total"], o["client"], o["id"]
    when = date.fromisoformat(o["date"])
    L = cfg["L"]
    if kind == "kp":
        return build_kp(cfg, total, CONTACT_TEXT, client, "КП-" + oid), f"KP-{oid}_pobutivka_{L}m.pdf", f"Комерційна пропозиція КП-{oid}"
    if kind == "inv":
        return (build_invoice(cfg, total, client, oid, when, kp_no="КП-" + oid),
                f"Rahunok-{oid}.pdf", f"Рахунок на оплату № {oid} від {when:%d.%m.%Y} — {fmt(total)} грн")
    return (build_contract(cfg, total, client, oid, when, PREPAY, TERM_DAYS, WARRANTY_M),
            f"Dogovir-{oid}.pdf", f"Договір № {oid} від {when:%d.%m.%Y} — {fmt(total)} грн")


def docs_kb(oid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=DOCS["inv"], callback_data=f"d:inv:{oid}"),
         InlineKeyboardButton(text=DOCS["ctr"], callback_data=f"d:ctr:{oid}"),
         InlineKeyboardButton(text=DOCS["kp"], callback_data=f"d:kp:{oid}")],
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
        f"Дах: {RF[c['r']].lower()}" + (", металочерепиця" if c["r"] == "hip" or (c["r"] == "gable" and c["rm"] == "tile") else ""),
        f"Обшивка: {html.escape(EXT[c['e']])} · Колір: {COL[c['c']][1]}",
        f"Всередині: {html.escape(FIN[c['fin']])}",
        f"Вікна: {c['w']}" + (" · " + ", ".join(extra) if extra else ""),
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
async def start(m: Message):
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
        order = {"id": new_id(), "date": date.today().isoformat(), "cfg": cfg, "total": total, "client": client,
                 "user_id": m.from_user.id, "user": m.from_user.full_name, "username": m.from_user.username or ""}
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
        caption=text + "\n\nКомерційна пропозиція у PDF. Ціна без доставки, остаточну вартість підтверджує менеджер.",
        reply_markup=after_kb(),
    )
    await bot.send_document(
        ADMIN_CHAT_ID, BufferedInputFile(pdf, filename=fname),
        caption=f"🆕 Заявка № {order['id']} від {who(m)}\n\n{text}\n\nЗгенерувати документ:",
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
    try:
        await bot.send_document(o["user_id"], BufferedInputFile(pdf, filename=fname), caption=caption)
    except Exception as e:
        logging.warning("send to client %s: %s", o["user_id"], e)
        await bot.send_message(q.message.chat.id, f"❌ Не вдалося надіслати клієнту (міг заблокувати бота): {html.escape(str(e))}")
        return
    await bot.send_message(q.message.chat.id, f"✅ {html.escape(caption)} — надіслано клієнту {html.escape(o.get('user', ''))}")


@dp.message(Command("orders"))
async def orders_cmd(m: Message):
    if not is_admin(m.chat.id):
        return
    last = sorted(ORDERS.values(), key=lambda o: o["id"], reverse=True)[:10]
    if not last:
        await m.answer("Заявок поки немає.")
        return
    for o in last:
        cl = " · ".join(html.escape(x) for x in (o["client"].get("name"), o["client"].get("phone")) if x) or html.escape(o.get("user", ""))
        await m.answer(f"<b>№ {o['id']}</b> · {cl}\nПобутівка {o['cfg']['L']},0 × 2,4 м · {fmt(o['total'])} грн",
                       reply_markup=docs_kb(o["id"]))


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
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
