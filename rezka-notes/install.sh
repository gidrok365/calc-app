#!/usr/bin/env bash
# REZKA Notes installer: puts the "music -> notes" bot into the rezka folder on this VPS,
# reuses the old REZKA bot token and switches the old REZKA project off (stopped, not deleted).
# Usage: curl -fsSLO <raw-url>/install.sh && sudo bash install.sh
set -euo pipefail

BASE="${BASE:-https://raw.githubusercontent.com/gidrok365/calc-app/rezka-notes/rezka-notes}"
FILES="bot.py transcribe.py requirements.txt Dockerfile compose.yaml"
say()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!! %s\033[0m\n' "$*"; }

[ "$(id -u)" = 0 ] || { echo "Запустите через sudo: sudo bash install.sh"; exit 1; }
command -v docker >/dev/null || { echo "Docker не найден."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Нужен docker compose v2."; exit 1; }

# ---------- 1. find the rezka folder ----------
say "Ищу папку rezka"
if [ -z "${REZKA_DIR:-}" ]; then
  mapfile -t CANDS < <(find /opt /srv /home /root /var/www -maxdepth 3 -type d -iname 'rezka*' \
                        -not -iname '*notes*' -not -path '*/notes-bot*' 2>/dev/null | sort -u)
  # also folders of docker compose projects called rezka
  while read -r wd; do [ -n "$wd" ] && CANDS+=("$wd"); done < <(
    docker ps -a --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null \
      | grep -i rezka | grep -v notes-bot | sort -u)
  mapfile -t CANDS < <(printf '%s\n' "${CANDS[@]}" | awk 'NF' | sort -u)
  if [ "${#CANDS[@]}" -eq 0 ]; then
    REZKA_DIR=/opt/rezka; warn "Папка rezka не найдена — создам $REZKA_DIR"
  elif [ "${#CANDS[@]}" -eq 1 ]; then
    REZKA_DIR="${CANDS[0]}"
  else
    echo "Нашёл несколько:"; for i in "${!CANDS[@]}"; do echo "  $((i+1))) ${CANDS[$i]}"; done
    read -rp "Номер папки REZKA [1]: " n </dev/tty; REZKA_DIR="${CANDS[$(( ${n:-1} - 1 ))]}"
  fi
fi
mkdir -p "$REZKA_DIR"; APP="$REZKA_DIR/notes-bot"; mkdir -p "$APP"
echo "Папка: $REZKA_DIR  →  новый бот в $APP"

# ---------- 2. find what the old REZKA runs as ----------
say "Ищу запущенный старый REZKA"
mapfile -t OLD_CT < <(docker ps -a --format '{{.ID}} {{.Names}} {{.Image}} {{.Label "com.docker.compose.project.working_dir"}}' \
                      | grep -i rezka | grep -viE 'rezka-notes|caddy' | awk '{print $1}')
# NB: the shared Caddy (HTTPS for apex-racing, alias, ...) may live under a rezka folder; it is never stopped.
mapfile -t OLD_UNITS < <(systemctl list-unit-files --type=service --no-legend 2>/dev/null \
                         | awk '{print $1}' | grep -i rezka | grep -v rezka-notes || true)
PM2_USERS=()
for h in /root /home/*; do
  u=$(basename "$h"); [ "$h" = /root ] && u=root
  if [ -d "$h/.pm2" ] && command -v pm2 >/dev/null; then
    sudo -u "$u" pm2 jlist 2>/dev/null | grep -qi rezka && PM2_USERS+=("$u")
  fi
done
for c in "${OLD_CT[@]}"; do echo "  docker: $(docker ps -a --format '{{.Names}} ({{.Status}})' -f id="$c")"; done
for u in "${OLD_UNITS[@]}"; do echo "  systemd: $u ($(systemctl is-active "$u" 2>/dev/null || true))"; done
for u in "${PM2_USERS[@]}"; do echo "  pm2 (пользователь $u)"; done
[ ${#OLD_CT[@]} -eq 0 ] && [ ${#OLD_UNITS[@]} -eq 0 ] && [ ${#PM2_USERS[@]} -eq 0 ] && echo "  (не найден — возможно, уже выключен)"

# ---------- 3. take the token from the old project (never printed) ----------
say "Беру токен старого бота"
TOKEN="${BOT_TOKEN:-}"
grab() { grep -hsE '^[[:space:]]*(export[[:space:]]+)?BOT_TOKEN=' "$@" 2>/dev/null | tail -1 \
          | sed -E 's/^[[:space:]]*(export[[:space:]]+)?BOT_TOKEN=//; s/^["'\'']//; s/["'\'']\s*$//' || true; }
if [ -z "$TOKEN" ] && [ -f "$APP/.env" ]; then TOKEN=$(grab "$APP/.env"); fi
if [ -z "$TOKEN" ]; then
  mapfile -t ENVF < <(find "$REZKA_DIR" -maxdepth 3 -type f \( -name '.env' -o -name '.env.*' -o -name '*.env' \) \
                        -not -name '*example*' -not -path '*/notes-bot/*' 2>/dev/null)
  [ ${#ENVF[@]} -gt 0 ] && TOKEN=$(grab "${ENVF[@]}")
fi
if [ -z "$TOKEN" ]; then
  for c in "${OLD_CT[@]}"; do
    t=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | sed -n 's/^BOT_TOKEN=//p' | tail -1)
    [ -n "$t" ] && TOKEN="$t" && break
  done
fi
if [ -z "$TOKEN" ]; then
  for u in "${OLD_UNITS[@]}"; do
    t=$(systemctl show -p Environment --value "$u" | tr ' ' '\n' | sed -n 's/^BOT_TOKEN=//p' | tail -1)
    [ -z "$t" ] && for f in $(systemctl show -p EnvironmentFiles --value "$u" | grep -oE '/[^ ]+' ); do t=$(grab "$f"); [ -n "$t" ] && break; done
    [ -n "$t" ] && TOKEN="$t" && break
  done
fi
if [ -z "$TOKEN" ]; then
  warn "Токен в настройках старого REZKA не найден."
  read -rsp "Вставьте BOT_TOKEN бота REZKA (ввод скрыт): " TOKEN </dev/tty; echo
fi
ME=$(curl -fsS "https://api.telegram.org/bot${TOKEN}/getMe" || true)
echo "$ME" | grep -q '"ok":true' || { echo "Токен не подошёл (getMe не прошёл)."; exit 1; }
BOTNAME=$(echo "$ME" | sed -n 's/.*"username":"\([^"]*\)".*/\1/p')
echo "Бот: @$BOTNAME"

# ---------- 4. download the new bot ----------
say "Скачиваю новый бот"
for f in $FILES; do curl -fsSL "$BASE/$f" -o "$APP/$f"; done
umask 077
printf 'BOT_TOKEN=%s\nMAX_SECONDS=600\nPARALLEL_JOBS=1\n# ALLOWED_IDS=123,456  (пусто = доступ всем)\n' "$TOKEN" > "$APP/.env"
chmod 600 "$APP/.env"; unset TOKEN
say "Собираю образ (первый раз 3–8 минут)"
( cd "$APP" && docker compose build )

# ---------- 5. switch the old REZKA off (stop + disable autostart, nothing deleted) ----------
say "Отключаю старый REZKA"
LOGF="$APP/stopped-old.txt"; : > "$LOGF"
for c in "${OLD_CT[@]}"; do
  n=$(docker inspect -f '{{.Name}}' "$c" | sed 's#^/##')
  docker update --restart=no "$c" >/dev/null; docker stop "$c" >/dev/null || true
  echo "docker $n" | tee -a "$LOGF"
done
for u in "${OLD_UNITS[@]}"; do systemctl disable --now "$u" 2>/dev/null || true; echo "systemd $u" | tee -a "$LOGF"; done
for u in "${PM2_USERS[@]}"; do
  for p in $(sudo -u "$u" pm2 jlist | grep -oE '"name":"[^"]*rezka[^"]*"' -i | cut -d'"' -f4 | grep -vi notes); do
    sudo -u "$u" pm2 stop "$p" >/dev/null && echo "pm2 $u $p" | tee -a "$LOGF"
  done
  sudo -u "$u" pm2 save >/dev/null 2>&1 || true
done
LEFT=$(pgrep -af 'rezka|audio_shelf' | grep -viE 'install\.sh|notes-bot|grep' || true)
[ -n "$LEFT" ] && warn "Ещё похожие процессы (проверьте, не старый ли это бот):" && echo "$LEFT"

# ---------- 6. start ----------
say "Запускаю"
( cd "$APP" && docker compose up -d )
sleep 25
docker logs --tail 15 rezka-notes 2>&1 | grep -v BOT_TOKEN || true
if docker logs rezka-notes 2>&1 | grep -q 'Conflict'; then
  warn "Telegram пишет Conflict: этот токен ещё где-то работает (например, REZKA на Render). Остановите там сервис."
fi
cat <<EOF

Готово. Бот @$BOTNAME теперь отвечает нотами: отправьте ему mp3 или голосовое.
  Логи:        docker logs -f rezka-notes
  Перезапуск:  cd $APP && docker compose restart
  Что выключено: $LOGF
Вернуть старый REZKA: cd $APP && docker compose down, затем запустить то, что в $LOGF
  (docker start <имя> / systemctl enable --now <unit> / pm2 start <имя>).
EOF
