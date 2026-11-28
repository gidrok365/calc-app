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
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from kp import build_kp
from pricing import COLORS, fmt, quote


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


def describe(cfg: dict, total: int) -> str:
    opts = [n for n, on in (("утеплення", cfg["ins"]), ("електрика", cfg["elec"]), ("санвузол", cfg["bath"])) if on]
    return (
        f"<b>Побутівка {cfg['len']},0 × 2,4 × 2,5 м</b>\n"
        f"Вікна: {cfg['win']} · Колір: {COLORS[cfg['color']]}\n"
        f"Опції: {', '.join(opts) if opts else 'без опцій'}\n"
        f"<b>Вартість: {fmt(total)} грн</b>"
    )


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
        cfg, _rows, total = quote(raw)
        pdf = await asyncio.to_thread(build_kp, cfg, total, CONTACT_TEXT)
    except Exception:
        logging.exception("bad web_app_data: %r", m.web_app_data.data)
        await m.answer("Не вдалося сформувати пропозицію, спробуйте ще раз.", reply_markup=main_kb())
        return
    text = describe(cfg, total)
    LAST_QUOTE[m.from_user.id] = text
    fname = f"KP_pobutivka_{cfg['len']}m.pdf"
    await m.answer_document(
        BufferedInputFile(pdf, filename=fname),
        caption=text + "\n\nКомерційна пропозиція у PDF. Ціна орієнтовна. Передайте номер, і менеджер уточнить деталі.",
        reply_markup=after_kb(),
    )
    await bot.send_document(
        ADMIN_CHAT_ID, BufferedInputFile(pdf, filename=fname), caption=f"🆕 Заявка від {who(m)}\n\n{text}"
    )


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
