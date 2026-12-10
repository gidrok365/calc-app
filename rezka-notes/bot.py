"""REZKA Notes — Telegram bot: send music, get sheet music (PDF + MIDI)."""
import asyncio
import logging
import os
import tempfile

from telegram import BotCommand, Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

import transcribe

logging.basicConfig(format='%(asctime)s %(levelname)s %(name)s: %(message)s', level=logging.INFO)
logging.getLogger('httpx').setLevel(logging.WARNING)
log = logging.getLogger('rezka-notes')

TOKEN = os.environ['BOT_TOKEN']
ALLOWED = {int(x) for x in os.environ.get('ALLOWED_IDS', '').replace(' ', '').split(',') if x}
TG_LIMIT = 20 * 1024 * 1024  # Bot API download limit
JOBS = asyncio.Semaphore(int(os.environ.get('PARALLEL_JOBS', '1')))
waiting = 0

HELLO = (
    '🎼 Пришлите музыку — верну ноты.\n\n'
    'Подходит: аудиофайл (mp3, wav, m4a, ogg, flac), голосовое сообщение или видео.\n'
    'Ответ: PDF с партитурой (мелодия + бас), MIDI и тональность с темпом.\n\n'
    f'Ограничения: файл до 20 МБ (лимит Telegram), анализируются первые '
    f'{transcribe.MAX_SECONDS // 60} мин. Расшифровка автоматическая и черновая — '
    'лучше всего работает на соло-инструменте или простой мелодии.'
)


def allowed(update: Update) -> bool:
    return not ALLOWED or (update.effective_user and update.effective_user.id in ALLOWED)


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELLO)


async def on_media(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    global waiting
    msg = update.message
    if not allowed(update):
        await msg.reply_text('Бот закрыт для общего доступа.')
        return
    media = msg.audio or msg.voice or msg.video or msg.video_note or msg.document
    if msg.document and not (msg.document.mime_type or '').startswith(('audio/', 'video/')) \
            and not (msg.document.file_name or '').lower().endswith(
                ('.mp3', '.wav', '.m4a', '.ogg', '.oga', '.flac', '.aac', '.opus', '.mp4', '.webm')):
        await msg.reply_text('Это не похоже на аудио. Пришлите mp3, wav, m4a, ogg или flac.')
        return
    if media.file_size and media.file_size > TG_LIMIT:
        await msg.reply_text('Файл больше 20 МБ — Telegram не даёт ботам скачивать такие. '
                             'Сожмите в mp3 128 kbps или обрежьте нужный фрагмент.')
        return

    title = getattr(media, 'title', None) or getattr(media, 'file_name', None) or 'Транскрипция'
    performer = getattr(media, 'performer', None)
    if performer and getattr(media, 'title', None):
        title = f'{performer} — {title}'
    title = os.path.splitext(title)[0] if title.lower().endswith(('.mp3', '.wav', '.m4a', '.ogg', '.flac')) else title

    waiting += 1
    status = await msg.reply_text('⏳ В очереди…' if waiting > 1 else '⏳ Слушаю и расписываю ноты, это 1–3 минуты…')
    tmpdir = tempfile.mkdtemp(prefix='tg_')
    res = None
    try:
        async with JOBS:
            await status.edit_text('⏳ Слушаю и расписываю ноты, это 1–3 минуты…')
            await ctx.bot.send_chat_action(msg.chat_id, ChatAction.UPLOAD_DOCUMENT)
            f = await media.get_file()
            src = os.path.join(tmpdir, 'src')
            await f.download_to_drive(src)
            res = await asyncio.to_thread(transcribe.transcribe, src, title)
        safe = ''.join(c for c in title if c.isalnum() or c in ' -_').strip()[:60] or 'notes'
        caption = (f'🎼 {title}\n'
                   f'Тональность: {res.key} · темп ≈ {res.tempo} BPM · {res.bars} тактов\n'
                   f'Чаще всего звучат: {res.scale_notes}\n'
                   'Черновик: сверяйте на слух, MIDI можно открыть в MuseScore.')
        with open(res.pdf, 'rb') as pdf:
            await msg.reply_document(pdf, filename=f'{safe}.pdf', caption=caption[:1024])
        with open(res.midi, 'rb') as mid:
            await msg.reply_document(mid, filename=f'{safe}.mid')
        await status.delete()
    except Exception as e:  # noqa: BLE001
        log.exception('transcription failed')
        text = str(e) if isinstance(e, ValueError) else 'Не получилось расшифровать этот файл. Попробуйте другой формат или фрагмент покороче.'
        await status.edit_text('⚠️ ' + text)
    finally:
        waiting -= 1
        if res:
            transcribe.cleanup(res)
        transcribe.cleanup(tmpdir)


async def other(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Пришлите аудиофайл или голосовое — верну ноты. /start — подробнее.')


async def post_init(app: Application):
    await app.bot.set_my_commands([BotCommand('start', 'Как пользоваться')])
    try:
        await app.bot.set_my_short_description('Пришлите музыку — получите ноты (PDF + MIDI)')
        await app.bot.set_my_description(HELLO)
    except Exception:  # noqa: BLE001
        log.warning('could not set description')
    log.info('bot started as @%s', (await app.bot.get_me()).username)


def main():
    app = Application.builder().token(TOKEN).post_init(post_init).concurrent_updates(True).build()
    app.add_handler(CommandHandler(['start', 'help'], start))
    media = filters.AUDIO | filters.VOICE | filters.VIDEO | filters.VIDEO_NOTE | filters.Document.ALL
    app.add_handler(MessageHandler(media, on_media))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, other))
    # drop_pending_updates: ignore old messages addressed to the previous REZKA bot
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()
