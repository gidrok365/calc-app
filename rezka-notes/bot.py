"""REZKA Notes — Telegram bot + Mini App: send music, get sheet music (PDF + MIDI)."""
import asyncio
import logging
import os
import re
import tempfile

from aiohttp import web
from telegram import (BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats,
                      InlineKeyboardButton, InlineKeyboardMarkup, InputMediaDocument, MenuButtonWebApp, Update, WebAppInfo)
from telegram.constants import ChatAction, ChatMemberStatus, ChatType
from telegram.error import BadRequest
from telegram.ext import (Application, ChatMemberHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

import transcribe
from jobs import Job, Queue
from web import make_app

logging.basicConfig(format='%(asctime)s %(levelname)s %(name)s: %(message)s', level=logging.INFO)
logging.getLogger('httpx').setLevel(logging.WARNING)
log = logging.getLogger('rezka-notes')

TOKEN = os.environ['BOT_TOKEN']
WEBAPP_URL = os.environ.get('WEBAPP_URL', '').rstrip('/')
PORT = int(os.environ.get('PORT', '8080'))
ALLOWED = {int(x) for x in os.environ.get('ALLOWED_IDS', '').replace(' ', '').split(',') if x}
TG_LIMIT = 20 * 1024 * 1024  # Bot API download limit
AUDIO_EXT = ('.mp3', '.wav', '.m4a', '.ogg', '.oga', '.flac', '.aac', '.opus', '.mp4', '.webm', '.mov')
QUEUE = Queue()
BOT_USERNAME = ''


def hello():
    lim = transcribe.MAX_SECONDS // 60
    return ('🎼 Пришлите музыку — верну ноты.\n\n'
            'Аудиофайл (mp3, wav, m4a, ogg, flac), голосовое или видео → PDF с партитурой, '
            'Guitar Pro с табами (гитара + бас), MIDI, тональность и темп.\n\n'
            '📱 В приложении — загрузка файлов до 50 МБ, превью нот и история.\n'
            '👥 В группе: ответьте на аудио командой /notes. Если сделать бота админом — '
            'он будет расписывать каждое аудио сам.\n\n'
            f'В чате файл до 20 МБ (лимит Telegram), анализируются первые {lim} мин. '
            'Расшифровка черновая — лучше всего на соло-инструменте или простой мелодии.')


def private_kb():
    rows = []
    if WEBAPP_URL:
        rows.append([InlineKeyboardButton('📱 Открыть приложение', web_app=WebAppInfo(WEBAPP_URL))])
    if BOT_USERNAME:
        rows.append([InlineKeyboardButton('👥 Добавить в группу',
                                          url=f'https://t.me/{BOT_USERNAME}?startgroup=notes')])
    return InlineKeyboardMarkup(rows) if rows else None


def group_kb():
    if not BOT_USERNAME:
        return None
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        '📱 Приложение (в личке)', url=f'https://t.me/{BOT_USERNAME}?start=app')]])


def allowed(update: Update) -> bool:
    return not ALLOWED or (update.effective_user and update.effective_user.id in ALLOWED)


def media_of(msg):
    if not msg:
        return None
    m = msg.audio or msg.voice or msg.video or msg.video_note
    if m:
        return m
    d = msg.document
    if d and ((d.mime_type or '').startswith(('audio/', 'video/'))
              or (d.file_name or '').lower().endswith(AUDIO_EXT)):
        return d
    return None


def title_of(media):
    title = getattr(media, 'title', None) or getattr(media, 'file_name', None) or 'Транскрипция'
    performer = getattr(media, 'performer', None)
    if performer and getattr(media, 'title', None):
        title = f'{performer} — {title}'
    if title.lower().endswith(AUDIO_EXT):
        title = os.path.splitext(title)[0]
    return title[:80]


def caption_of(job):
    r = job.result
    return (f'🎼 {job.title}\n'
            f'Тональность: {r.get("key")} · темп ≈ {r.get("tempo")} BPM · {r.get("bars")} тактов\n'
            f'Чаще всего звучат: {r.get("scale")}\n'
            'Ниже — Guitar Pro (табы гитары и баса) и MIDI. Черновик: сверяйте на слух.')[:1024]


async def send_result(bot, chat_id, job, reply_to=None, thread_id=None):
    safe = re.sub(r'[^\w\- ]', '', job.title).strip()[:60] or 'notes'
    kw = {'reply_to_message_id': reply_to, 'message_thread_id': thread_id}
    kw = {k: v for k, v in kw.items() if v}
    with open(os.path.join(job.dir, 'score.pdf'), 'rb') as pdf:
        await bot.send_document(chat_id, pdf, filename=f'{safe}.pdf', caption=caption_of(job), **kw)
    extra = {k: v for k, v in kw.items() if k == 'message_thread_id'}
    files = [(os.path.join(job.dir, 'score.gp5'), f'{safe}.gp5'),
             (os.path.join(job.dir, 'score.mid'), f'{safe}.mid')]
    files = [(p, n) for p, n in files if os.path.exists(p)]
    if len(files) > 1:
        handles = [open(p, 'rb') for p, _ in files]
        try:
            await bot.send_media_group(chat_id, [InputMediaDocument(h, filename=n)
                                                 for h, (_, n) in zip(handles, files)], **extra)
        finally:
            for h in handles:
                h.close()
    elif files:
        with open(files[0][0], 'rb') as h:
            await bot.send_document(chat_id, h, filename=files[0][1], **extra)


async def process(update: Update, ctx: ContextTypes.DEFAULT_TYPE, msg, media):
    """Download media from msg, run the job, answer in update's chat."""
    chat = update.effective_chat
    reply_to = msg.message_id
    thread = msg.message_thread_id if msg.is_topic_message else None
    if media.file_size and media.file_size > TG_LIMIT:
        hint = ' Или загрузите его через приложение — там до 50 МБ.' if WEBAPP_URL else ''
        await update.effective_message.reply_text(
            'Файл больше 20 МБ — Telegram не даёт ботам скачивать такие из чата.' + hint,
            reply_markup=private_kb() if chat.type == ChatType.PRIVATE else group_kb())
        return
    status = await update.effective_message.reply_text('⏳ Принял, скачиваю…')
    try:
        f = await media.get_file()
        fd, src = tempfile.mkstemp(prefix='tg_')
        os.close(fd)
        await f.download_to_drive(src)
        job = QUEUE.submit(Job(update.effective_user.id, title_of(media), 'chat', chat.id), src)
        last = ''
        while not job.done.is_set():
            ahead = sum(1 for x in list(QUEUE.q._queue) if x is not job)  # noqa: SLF001
            text = (f'⏳ В очереди, передо мной {ahead}…' if job.status == 'queued' and ahead
                    else f'⏳ {job.public()["stage"]}… (обычно 1–3 мин)')
            if text != last:
                try:
                    await status.edit_text(text)
                except BadRequest:
                    pass
                last = text
            await ctx.bot.send_chat_action(chat.id, ChatAction.UPLOAD_DOCUMENT,
                                           message_thread_id=thread)
            try:
                await asyncio.wait_for(job.done.wait(), timeout=4)
            except asyncio.TimeoutError:
                pass
        if job.status != 'done':
            await status.edit_text('⚠️ ' + (job.error or 'Не получилось расшифровать.'))
            return
        await send_result(ctx.bot, chat.id, job, reply_to=reply_to, thread_id=thread)
        await status.delete()
    except Exception:  # noqa: BLE001
        log.exception('chat job failed')
        try:
            await status.edit_text('⚠️ Не получилось обработать этот файл. Попробуйте другой формат.')
        except Exception:  # noqa: BLE001
            pass


# ---------- private chat ----------
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != ChatType.PRIVATE:
        await update.effective_message.reply_text(
            'Ответьте на аудио командой /notes — пришлю ноты.', reply_markup=group_kb())
        return
    await update.effective_message.reply_text(hello(), reply_markup=private_kb())


async def on_private_media(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not allowed(update):
        await msg.reply_text('Бот закрыт для общего доступа.')
        return
    media = media_of(msg)
    if not media:
        await msg.reply_text('Это не похоже на аудио. Пришлите mp3, wav, m4a, ogg или flac.')
        return
    await process(update, ctx, msg, media)


async def private_other(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        'Пришлите аудиофайл или голосовое — верну ноты.', reply_markup=private_kb())


# ---------- groups ----------
async def notes_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    target = msg.reply_to_message
    media = media_of(target) or media_of(msg)
    if not media:
        await msg.reply_text('Ответьте этой командой на сообщение с аудио, голосовым или видео — '
                             'пришлю ноты и табы.')
        return
    if not allowed(update):
        return
    await process(update, ctx, target if media_of(target) else msg, media)


async def on_group_media(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # arrives only when the bot is admin (or privacy mode is off): transcribe automatically
    msg = update.effective_message
    media = media_of(msg)
    if media and allowed(update):
        await process(update, ctx, msg, media)


async def on_added(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cm = update.my_chat_member
    if cm.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    old, new = cm.old_chat_member.status, cm.new_chat_member.status
    joined = old in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED) and new in (
        ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR)
    promoted = new == ChatMemberStatus.ADMINISTRATOR and old != new
    try:
        if joined and new != ChatMemberStatus.ADMINISTRATOR:
            await ctx.bot.send_message(cm.chat.id,
                '🎼 Привет! Я расписываю музыку в ноты.\n'
                'Ответьте на аудио или голосовое командой /notes — пришлю PDF и MIDI.\n'
                'Сделайте меня админом — буду расписывать каждое аудио в чате сам.')
        elif joined or promoted:
            await ctx.bot.send_message(cm.chat.id,
                '🎼 Я админ — буду автоматически расписывать в ноты каждое аудио, '
                'голосовое и видео в этом чате. Команда /notes тоже работает.')
    except Exception:  # noqa: BLE001
        log.warning('greeting failed in %s', cm.chat.id)


# ---------- startup ----------
async def post_init(app: Application):
    global BOT_USERNAME
    me = await app.bot.get_me()
    BOT_USERNAME = me.username
    await app.bot.set_my_commands([BotCommand('start', 'Как пользоваться')],
                                  scope=BotCommandScopeAllPrivateChats())
    await app.bot.set_my_commands([BotCommand('notes', 'Расписать в ноты (ответом на аудио)')],
                                  scope=BotCommandScopeAllGroupChats())
    try:
        await app.bot.set_my_short_description('Пришлите музыку — получите ноты, табы Guitar Pro и MIDI')
        await app.bot.set_my_description(hello()[:512])
        if WEBAPP_URL:
            await app.bot.set_chat_menu_button(menu_button=MenuButtonWebApp('Ноты', WebAppInfo(WEBAPP_URL)))
    except Exception:  # noqa: BLE001
        log.warning('could not set description/menu')

    asyncio.get_running_loop().create_task(QUEUE.worker())

    async def send_from_app(chat_id, job):
        await send_result(app.bot, chat_id, job)

    webapp = make_app(QUEUE, TOKEN, send_from_app, ALLOWED or None)
    runner = web.AppRunner(webapp, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, '0.0.0.0', PORT).start()
    app.bot_data['runner'] = runner
    log.info('bot started as @%s, web on :%d, app url %s', BOT_USERNAME, PORT, WEBAPP_URL or '-')


async def post_shutdown(app: Application):
    r = app.bot_data.get('runner')
    if r:
        await r.cleanup()


def main():
    app = (Application.builder().token(TOKEN).post_init(post_init).post_shutdown(post_shutdown)
           .concurrent_updates(True).build())
    private = filters.ChatType.PRIVATE
    groups = filters.ChatType.GROUPS
    media = (filters.AUDIO | filters.VOICE | filters.VIDEO | filters.VIDEO_NOTE | filters.Document.ALL)
    app.add_handler(CommandHandler(['start', 'help'], start))
    app.add_handler(CommandHandler('notes', notes_cmd))
    app.add_handler(ChatMemberHandler(on_added, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(private & media, on_private_media))
    app.add_handler(MessageHandler(groups & media, on_group_media))
    app.add_handler(MessageHandler(private & ~filters.COMMAND & ~filters.StatusUpdate.ALL, private_other))
    # drop_pending_updates: ignore old messages addressed to the previous REZKA bot
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()
