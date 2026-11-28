#!/usr/bin/env bash
# Установка / обновление бота на Ubuntu/Debian VPS как systemd-сервис calcbot.
# Запуск:  curl -fsSL https://raw.githubusercontent.com/gidrok365/calc-app/main/deploy/install.sh | sudo bash
set -e
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo: ... | sudo bash"; exit 1; }
DIR=/opt/calcbot
REPO=https://github.com/gidrok365/calc-app.git

echo "== 1. Код и зависимости"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git curl >/dev/null
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" fetch -q origin main && git -C "$DIR" checkout -q main && git -C "$DIR" pull -q --ff-only origin main
else
  git clone -q -b main "$REPO" "$DIR"
fi
[ -x "$DIR/venv/bin/python" ] || python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install -q --upgrade pip
"$DIR/venv/bin/pip" install -q -r "$DIR/bot/requirements.txt"
echo "   $(git -C "$DIR" log -1 --format='%h %s')"

echo "== 2. Настройки bot/.env"
ENVF="$DIR/bot/.env"
# готовый .env можно заранее положить в /tmp/bot.env (scp с ПК), тогда спрашивать не будет
[ -s "$ENVF" ] || { [ -s /tmp/bot.env ] && install -m 600 /tmp/bot.env "$ENVF"; } || true
if [ -s "$ENVF" ]; then
  echo "   $ENVF уже есть — оставляю как есть"
else
  while :; do
    read -rsp "   BOT_TOKEN от @BotFather (ввод не виден): " TOK < /dev/tty; echo
    NAME=$(curl -fsS "https://api.telegram.org/bot$TOK/getMe" 2>/dev/null | sed -n 's/.*"username":"\([^"]*\)".*/\1/p')
    [ -n "$NAME" ] && { echo "   токен верный: @$NAME"; break; }
    echo "   Telegram не принял токен, введите ещё раз"
  done
  while :; do
    read -rp "   ADMIN_CHAT_ID (ваш chat id из @userinfobot): " CID < /dev/tty
    [[ "$CID" =~ ^-?[0-9]+$ ]] && break
    echo "   нужно число"
  done
  read -rp "   Телефон для КП (Enter — пропустить), напр. Тел.: +380937723399: " CONTACT < /dev/tty
  {
    echo "BOT_TOKEN=$TOK"
    echo "WEBAPP_URL=https://gidrok365.github.io/calc-app/"
    echo "ADMIN_CHAT_ID=$CID"
    echo "CONTACT_TEXT=$CONTACT"
    echo "# Реквизиты ФОП зашиты в bot/docs.py (fop()); переопределить: FOP_IBAN=..., FOP_PHONE=... и т.д., см. .env.example"
  } > "$ENVF"
  echo "   записано в $ENVF"
fi
chmod 600 "$ENVF"

echo "== 3. systemd-сервис calcbot"
cat > /etc/systemd/system/calcbot.service <<UNIT
[Unit]
Description=Hidrok calc Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=$DIR/bot
ExecStart=$DIR/venv/bin/python bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q calcbot
systemctl restart calcbot

echo "== 7. Команда обновления: sudo calcbot-update"
cat > /usr/local/bin/calcbot-update <<'UPD'
#!/usr/bin/env bash
set -e
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
cd /opt/calcbot && git pull --ff-only origin main
/opt/calcbot/venv/bin/pip install -q -r bot/requirements.txt
systemctl restart calcbot
sleep 3
systemctl --no-pager status calcbot | head -5
UPD
chmod 755 /usr/local/bin/calcbot-update

echo "== 4. Проверка"
sleep 6
systemctl --no-pager status calcbot | head -12 || true
echo "---- последние 20 строк лога"
journalctl -u calcbot -n 20 --no-pager || true
if systemctl is-active -q calcbot && ! journalctl -u calcbot -n 30 --no-pager | grep -qiE "traceback|unauthorized|conflict"; then
  echo "✅ calcbot работает."
else
  echo "⚠️  Проверьте лог выше. 'Conflict' = бот ещё запущен где-то ещё (start.bat на ПК)."
fi
echo
echo "‼️  Закройте start.bat на ПК: два экземпляра бота на polling мешают друг другу."
echo "Логи вживую: journalctl -u calcbot -f   ·   Обновить: sudo calcbot-update"
