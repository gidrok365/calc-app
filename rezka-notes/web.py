"""Mini App backend: upload audio, follow progress, preview and send results."""
import hashlib
import hmac
import json
import logging
import os
import re
import tempfile
import time
from urllib.parse import parse_qsl

from aiohttp import web

from jobs import Job

log = logging.getLogger('rezka-notes.web')
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'webapp')
MAX_UPLOAD = int(os.environ.get('MAX_UPLOAD_MB', '50')) * 1024 * 1024
SAFE = re.compile(r'^[A-Za-z0-9_-]{8,40}$')
FILE_OK = re.compile(r'^score(-page\d+)?\.(png|pdf|mid|gp5)$')


def check_init_data(init_data, token, max_age=7 * 86400):
    """Validate Telegram WebApp initData, return the user dict or None."""
    if not init_data:
        return None
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    got = pairs.pop('hash', None)
    if not got:
        return None
    check = '\n'.join(f'{k}={v}' for k, v in sorted(pairs.items()))
    secret = hmac.new(b'WebAppData', token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, got):
        return None
    if time.time() - int(pairs.get('auth_date', '0')) > max_age:
        return None
    try:
        return json.loads(pairs.get('user', '{}')) or None
    except ValueError:
        return None


def make_app(queue, token, send_result, allowed=None):
    app = web.Application(client_max_size=MAX_UPLOAD + 1024 * 1024)

    def user_of(request):
        u = check_init_data(request.headers.get('X-Init-Data', ''), token)
        if not u:
            raise web.HTTPUnauthorized(text='Откройте приложение из Telegram')
        if allowed and u['id'] not in allowed:
            raise web.HTTPForbidden(text='Нет доступа')
        return u

    def job_of(request, uid=None):
        jid = request.match_info['jid']
        j = queue.jobs.get(jid) if SAFE.match(jid) else None
        if not j or (uid is not None and j.user_id != uid):
            raise web.HTTPNotFound()
        return j

    async def index(request):
        return web.FileResponse(os.path.join(STATIC, 'index.html'),
                                headers={'Cache-Control': 'no-cache'})

    async def health(request):
        return web.json_response({'ok': True, 'queue': queue.waiting()})

    async def list_jobs(request):
        u = user_of(request)
        return web.json_response([j.public() for j in queue.for_user(u['id'])])

    async def get_job(request):
        u = user_of(request)
        j = job_of(request, u['id'])
        data = j.public()
        if j.status == 'queued':
            ahead = [x for x in list(queue.q._queue) if x is not j]  # noqa: SLF001
            data['ahead'] = len(ahead)
        return web.json_response(data)

    async def upload(request):
        u = user_of(request)
        reader = await request.multipart()
        field = await reader.next()
        while field is not None and field.name != 'file':
            field = await reader.next()
        if field is None:
            raise web.HTTPBadRequest(text='Нет файла')
        from urllib.parse import unquote
        title = os.path.splitext(unquote(field.filename or 'Транскрипция'))[0][:80] or 'Транскрипция'
        fd, tmp = tempfile.mkstemp(prefix='up_')
        size = 0
        with os.fdopen(fd, 'wb') as f:
            while True:
                chunk = await field.read_chunk(1 << 16)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD:
                    os.remove(tmp)
                    raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=size,
                                                        text='Файл слишком большой')
                f.write(chunk)
        if size < 1000:
            os.remove(tmp)
            raise web.HTTPBadRequest(text='Пустой файл')
        job = queue.submit(Job(u['id'], title, 'app', chat_id=u['id']), tmp)
        log.info('app upload %s by %s (%d KB)', job.id, u['id'], size // 1024)
        return web.json_response(job.public())

    async def send(request):
        u = user_of(request)
        j = job_of(request, u['id'])
        if j.status != 'done':
            raise web.HTTPConflict(text='Ещё не готово')
        try:
            await send_result(u['id'], j)
        except Exception:  # noqa: BLE001
            log.exception('send failed')
            raise web.HTTPBadGateway(text='Не удалось отправить. Нажмите Start в боте и попробуйте снова.')
        return web.json_response({'ok': True})

    async def delete(request):
        u = user_of(request)
        j = job_of(request, u['id'])
        if j.status not in ('done', 'error'):
            raise web.HTTPConflict(text='Задание ещё в работе')
        queue.jobs.pop(j.id, None)
        import shutil
        shutil.rmtree(j.dir, ignore_errors=True)
        return web.json_response({'ok': True})

    async def file(request):
        # job ids are long random strings; files are served without initData so <img> works
        j = job_of(request)
        name = request.match_info['name']
        if not FILE_OK.match(name):
            raise web.HTTPNotFound()
        p = os.path.join(j.dir, name)
        if not os.path.exists(p):
            raise web.HTTPNotFound()
        safe = re.sub(r'[^\w\- ]', '', j.title).strip()[:60] or 'notes'
        headers = {'Cache-Control': 'private, max-age=86400'}
        if name.endswith(('.pdf', '.mid', '.gp5')) and request.query.get('dl'):
            ext = name.rsplit('.', 1)[1]
            from urllib.parse import quote
            headers['Content-Disposition'] = f"attachment; filename*=UTF-8''{quote(safe)}.{ext}"
        return web.FileResponse(p, headers=headers)

    app.router.add_get('/', index)
    app.router.add_get('/healthz', health)
    app.router.add_get('/api/jobs', list_jobs)
    app.router.add_post('/api/jobs', upload)
    app.router.add_get('/api/jobs/{jid}', get_job)
    app.router.add_post('/api/jobs/{jid}/send', send)
    app.router.add_delete('/api/jobs/{jid}', delete)
    app.router.add_get('/f/{jid}/{name}', file)
    return app
