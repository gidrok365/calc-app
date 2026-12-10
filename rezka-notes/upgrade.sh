#!/usr/bin/env bash
# REZKA Notes v2: Mini App + groups, switches the bot to the production REZKA token (@rezkamp3_bot).
# Run on the VPS: sudo bash upgrade.sh
set -euo pipefail
BASE="${BASE:-https://raw.githubusercontent.com/gidrok365/calc-app/rezka-notes/rezka-notes}"
APP="${APP:-/opt/apps/rezka/notes-bot}"
PROD_ENV="${PROD_ENV:-/opt/apps/rezka/production.app.env}"
CADDY="${CADDY:-caddy-caddy-1}"
say()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!! %s\033[0m\n' "$*"; }
[ "$(id -u)" = 0 ] || { echo "sudo bash upgrade.sh"; exit 1; }
[ -d "$APP" ] || { echo "Нет $APP — сначала install.sh"; exit 1; }

say "Токен @rezkamp3_bot"
grab() { grep -hsE '^[[:space:]]*(export[[:space:]]+)?BOT_TOKEN=' "$1" | tail -1 \
         | sed -E 's/^[[:space:]]*(export[[:space:]]+)?BOT_TOKEN=//; s/["'\'']//g; s/[[:space:]]+$//'; }
TOKEN="$(grab "$PROD_ENV" || true)"
[ -n "$TOKEN" ] || TOKEN="$(grab "$APP/.env")"
ME=$(curl -fsS "https://api.telegram.org/bot${TOKEN}/getMe" || true)
echo "$ME" | grep -q '"ok":true' || { echo "Токен не прошёл getMe"; exit 1; }
BOTNAME=$(echo "$ME" | sed -n 's/.*"username":"\([^"]*\)".*/\1/p'); echo "Бот: @$BOTNAME"
# anything else still running with this token?
for c in $(docker ps -q); do
  n=$(docker inspect -f '{{.Name}}' "$c" | sed 's#^/##'); [ "$n" = rezka-notes ] && continue
  if docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | grep -qF "BOT_TOKEN=$TOKEN"; then
    warn "контейнер $n работает с тем же токеном — останавливаю"
    docker update --restart=no "$c" >/dev/null; docker stop "$c" >/dev/null
    echo "docker $n" >> "$APP/stopped-old.txt"
  fi
done

say "Адрес мини-приложения"
SITES=$(docker inspect "$CADDY" -f '{{range .Mounts}}{{if eq .Destination "/etc/caddy/sites"}}{{.Source}}{{end}}{{end}}')
[ -n "$SITES" ] || SITES=/opt/apps/caddy/sites
SUFFIX=$(grep -hoE '^[a-z0-9-]+\.[0-9]+-[0-9]+-[0-9]+-[0-9]+\.sslip\.io' "$SITES"/*.caddy 2>/dev/null | head -1 | cut -d. -f2-)
if [ -z "$SUFFIX" ]; then IP=$(curl -fsS -4 https://api.ipify.org || hostname -I | awk '{print $1}'); SUFFIX="${IP//./-}.sslip.io"; fi
HOST="notes.$SUFFIX"; URL="https://$HOST"; echo "$URL"
NET=$(docker inspect "$CADDY" -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}' | awk '{print $1}')
echo "сеть Caddy: $NET, сайты: $SITES"

say "Скачиваю новую версию"
mkdir -p "$APP/webapp" "$APP/data"; chown -R 10001 "$APP/data"
for f in bot.py jobs.py web.py transcribe.py gpfile.py requirements.txt Dockerfile compose.yaml webapp/index.html; do
  curl -fsSL "$BASE/$f" -o "$APP/$f"
done
cat > "$APP/compose.override.yaml" <<EOF
services:
  rezka-notes:
    networks: [default, caddynet]
networks:
  caddynet:
    external: true
    name: $NET
EOF
umask 077
{ echo "BOT_TOKEN=$TOKEN"; echo "WEBAPP_URL=$URL"
  grep -E '^(MAX_SECONDS|PARALLEL_JOBS|ALLOWED_IDS|MAX_UPLOAD_MB)=' "$APP/.env" || true
  grep -qE '^MAX_SECONDS=' "$APP/.env" || echo "MAX_SECONDS=600"
} > "$APP/.env.new"
mv "$APP/.env.new" "$APP/.env"; chmod 600 "$APP/.env"; unset TOKEN
umask 022

say "Собираю и запускаю"
( cd "$APP" && docker compose up -d --build )

say "Caddy: $HOST"
cat > "$SITES/notes.caddy" <<EOF
$HOST {
	request_body {
		max_size 60MB
	}
	reverse_proxy rezka-notes:8080
}
EOF
docker exec "$CADDY" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile \
  || warn "Caddy не перезагрузился — проверьте $SITES/notes.caddy"

say "Проверка"
ok=""
for i in $(seq 1 20); do
  if curl -fsS -m 5 "$URL/healthz" >/dev/null 2>&1; then ok=1; break; fi; sleep 3
done
[ -n "$ok" ] && echo "HTTPS OK: $URL" || warn "$URL пока не отвечает (сертификат может выпускаться ещё минуту)"
sleep 3
docker logs --tail 6 rezka-notes 2>&1 | cut -c1-150
docker logs rezka-notes 2>&1 | grep -q Conflict && warn "Conflict: токен ещё где-то используется (Render?)"
echo
echo "Готово: @$BOTNAME · приложение $URL"
