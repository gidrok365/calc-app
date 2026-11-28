# Калькулятор побутівок: Telegram Mini App для @calcgidrok_bot

## Что вставить
1. Файл `webapp/index.html` перетащить на https://app.netlify.com/drop (или в Cloudflare Pages / GitHub Pages). Получите ссылку вида https://xxxx.netlify.app/ — это `WEBAPP_URL`.
2. Открыть `bot/.env` и заполнить три строки:
   - `BOT_TOKEN` — токен @calcgidrok_bot из @BotFather (токен не передавайте никому и не отправляйте в чаты);
   - `WEBAPP_URL` — ссылка из шага 1;
   - `ADMIN_CHAT_ID` — ваш chat id (узнать у @userinfobot).
3. Запуск:
   ```
   cd bot
   pip install -r requirements.txt
   python bot.py
   ```

## Важно
- Если @calcgidrok_bot уже где-то запущен (другой скрипт, n8n, Make), остановите его: два обработчика одного бота мешают друг другу, а polling снимает webhook.
- Цены и наценка 25% лежат в двух местах: блок `PRICING` в `webapp/index.html` и `bot/pricing.py`. Меняйте оба.
- `.env` не коммитьте в git.
