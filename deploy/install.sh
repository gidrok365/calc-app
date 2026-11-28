#!/usr/bin/env bash
# Установка бота на Linux VPS (Debian/Ubuntu) как systemd-сервис.
# Запуск от root:  curl -fsSL https://raw.githubusercontent.com/gidrok365/calc-app/main/deploy/install.sh | bash
set -e
[ "$(id -u)" = 0 ] || { echo "Запустите от root (sudo -i)"; exit 1; }
DIR=/opt/calcbot
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git >/dev/null
if [ -d "$DIR/.git" ]; then git -C "$DIR" pull -q; else git clone -q https://github.com/gidrok365/calc-app.git "$DIR"; fi
python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install -q -r "$DIR/bot/requirements.txt"
ENVF="$DIR/bot/.env"
# готовый .env можно заранее положить в /tmp/bot.env (scp с ПК), тогда токен вводить не нужно
[ -s "$ENVF" ] || { [ -s /tmp/bot.env ] && install -m 600 /tmp/bot.env "$ENVF"; } || true
if [ ! -s "$ENVF" ]; then
  read -rsp "BOT_TOKEN (ввод не виден): " TOK < /dev/tty; echo
  read -rp "ADMIN_CHAT_ID: " CID < /dev/tty
  printf 'BOT_TOKEN=%s\nWEBAPP_URL=https://gidrok365.github.io/calc-app/\nADMIN_CHAT_ID=%s\nCONTACT_TEXT=\n' "$TOK" "$CID" > "$ENVF"
  chmod 600 "$ENVF"
fi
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
systemctl enable --now calcbot
sleep 3
systemctl --no-pager status calcbot | head -8
echo "Готово. Логи: journalctl -u calcbot -f"
