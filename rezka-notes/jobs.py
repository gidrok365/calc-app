"""Job queue shared by the bot and the Mini App. One worker, results kept on disk."""
import asyncio
import json
import logging
import os
import secrets
import shutil
import time

import transcribe

log = logging.getLogger('rezka-notes.jobs')
DATA = os.environ.get('DATA_DIR', '/data')
JOBS_DIR = os.path.join(DATA, 'jobs')
KEEP_DAYS = int(os.environ.get('KEEP_DAYS', '30'))
KEEP_PER_USER = int(os.environ.get('KEEP_PER_USER', '30'))
STAGES = {
    'queued': 'В очереди',
    'decode': 'Читаю аудио',
    'rhythm': 'Ищу темп и тональность',
    'notes': 'Распознаю ноты',
    'engrave': 'Рисую партитуру',
    'done': 'Готово',
    'error': 'Ошибка',
}


class Job:
    def __init__(self, user_id, title, source='bot', chat_id=None, jid=None):
        self.id = jid or secrets.token_urlsafe(12)
        self.user_id = user_id
        self.chat_id = chat_id
        self.title = title
        self.source = source
        self.created = time.time()
        self.status = 'queued'
        self.error = None
        self.result = {}
        self.done = asyncio.Event()

    @property
    def dir(self):
        return os.path.join(JOBS_DIR, self.id)

    def public(self):
        return {'id': self.id, 'title': self.title, 'status': self.status,
                'stage': STAGES.get(self.status, self.status), 'error': self.error,
                'created': int(self.created), **self.result}

    def save(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'meta.json'), 'w', encoding='utf-8') as f:
            json.dump({**self.public(), 'user_id': self.user_id, 'chat_id': self.chat_id,
                       'source': self.source}, f, ensure_ascii=False)


class Queue:
    def __init__(self):
        self.q = asyncio.Queue()
        self.jobs = {}
        self._load()

    def _load(self):
        os.makedirs(JOBS_DIR, exist_ok=True)
        now = time.time()
        for jid in os.listdir(JOBS_DIR):
            p = os.path.join(JOBS_DIR, jid, 'meta.json')
            try:
                with open(p, encoding='utf-8') as f:
                    m = json.load(f)
            except (OSError, ValueError):
                shutil.rmtree(os.path.join(JOBS_DIR, jid), ignore_errors=True)
                continue
            if now - m.get('created', 0) > KEEP_DAYS * 86400 or m.get('status') not in ('done', 'error'):
                shutil.rmtree(os.path.join(JOBS_DIR, jid), ignore_errors=True)
                continue
            j = Job(m['user_id'], m['title'], m.get('source', 'bot'), m.get('chat_id'), jid)
            j.created, j.status, j.error = m['created'], m['status'], m.get('error')
            j.result = {k: m[k] for k in ('key', 'tempo', 'bars', 'seconds', 'scale', 'pages') if k in m}
            j.done.set()
            self.jobs[jid] = j

    def waiting(self):
        return self.q.qsize()

    def for_user(self, user_id):
        return sorted((j for j in self.jobs.values() if j.user_id == user_id),
                      key=lambda j: j.created, reverse=True)

    def submit(self, job, src_path):
        os.makedirs(job.dir, exist_ok=True)
        dst = os.path.join(job.dir, 'source')
        shutil.move(src_path, dst)
        self.jobs[job.id] = job
        job.save()
        # trim old jobs of this user
        for old in self.for_user(job.user_id)[KEEP_PER_USER:]:
            self.jobs.pop(old.id, None)
            shutil.rmtree(old.dir, ignore_errors=True)
        self.q.put_nowait(job)
        return job

    async def worker(self):
        loop = asyncio.get_running_loop()
        while True:
            job = await self.q.get()
            def progress(stage, job=job):
                loop.call_soon_threadsafe(setattr, job, 'status', stage)
            try:
                r = await asyncio.to_thread(
                    transcribe.transcribe, os.path.join(job.dir, 'source'), job.title,
                    os.environ.get('LILYPOND', 'lilypond'), job.dir, progress)
                job.result = {'key': r.key, 'tempo': r.tempo, 'bars': r.bars,
                              'seconds': round(r.seconds), 'scale': r.scale_notes,
                              'pages': r.pages or []}
                job.status = 'done'
            except ValueError as e:
                job.status, job.error = 'error', str(e)
            except Exception:  # noqa: BLE001
                log.exception('job %s failed', job.id)
                job.status, job.error = 'error', 'Не получилось расшифровать этот файл.'
            finally:
                src = os.path.join(job.dir, 'source')
                if os.path.exists(src):
                    os.remove(src)
                for f in ('score.ly',):
                    p = os.path.join(job.dir, f)
                    if os.path.exists(p):
                        os.remove(p)
                job.save()
                job.done.set()
                self.q.task_done()
