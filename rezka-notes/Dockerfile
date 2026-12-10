FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 DATA_DIR=/data PORT=8080
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg lilypond fonts-dejavu-core curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt && pip install --no-deps basic-pitch==0.4.0
COPY transcribe.py gpfile.py jobs.py web.py bot.py ./
COPY webapp ./webapp
RUN useradd -u 10001 -m bot && mkdir -p /data && chown bot /data
USER bot
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s CMD curl -fsS http://127.0.0.1:8080/healthz || exit 1
CMD ["python", "bot.py"]
