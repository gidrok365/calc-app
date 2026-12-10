# Автодеплой

- **Мини-приложение** (`index.html`, картинки) — GitHub Pages, публикуется само при каждом push в `main`:
  https://gidrok365.github.io/calc-app/
- **Бот** (`bot/`) — systemd-сервис `calcbot` на OVH VPS, `/opt/calcbot`. При push в `main` с изменениями в `bot/`
  GitHub Actions «Deploy bot to VPS» проверяет код, отправляет его на сервер, перезапускает только `calcbot`,
  проверяет, что бот поднялся без ошибок, иначе возвращает прошлую версию. Результат — в Telegram (@calcgidrok_bot,
  ADMIN_CHAT_ID) и во вкладке Actions. Ручной запуск: Actions → Deploy bot to VPS → Run workflow.
- Не перезаписываются при деплое: `bot/.env`, `bot/orders.json`, `venv/`. Бэкап перед каждым деплоем:
  `/opt/backups/app-deploy/calcbot/`. Журнал: `/var/lib/app-deploy/logs/calcbot.log`.
- `sudo calcbot-update` на сервере работает как раньше, но через тот же безопасный деплой.
- Нужны секреты репозитория `VPS_HOST`, `VPS_DEPLOY_KEY`, `VPS_KNOWN_HOSTS` (выводит `vps-autodeploy-bootstrap.sh`).
