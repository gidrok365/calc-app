# Калькулятор побутівок: Telegram Mini App для @calcgidrok_bot

## Быстрый запуск на Windows
Скачать https://github.com/gidrok365/calc-app/archive/refs/heads/main.zip, распаковать, дважды щёлкнуть `start.bat`. Он проверит Python, спросит BOT_TOKEN и ADMIN_CHAT_ID прямо в окне (создаст `bot\.env` сам), поставит зависимости и запустит бота.

## Что вставить
Калькулятор уже опубликован: https://gidrok365.github.io/calc-app/ (GitHub Pages, ветка main, корень). Править его нужно в `index.html` в корне; `webapp/index.html` — копия, держите их одинаковыми.

1. В `bot/` скопировать `.env.example` в `.env` и заполнить:
   - `BOT_TOKEN` — токен @calcgidrok_bot из @BotFather (никому не передавать, в git не коммитить);
   - `ADMIN_CHAT_ID` — ваш chat id (узнать у @userinfobot).
   `WEBAPP_URL` уже указан.
2. Запуск:
   ```
   cd bot
   pip install -r requirements.txt
   python bot.py
   ```

## КП в PDF
После заявки бот собирает PDF-КП (схема модели, комплектация без разбивки по суммам, итоговая цена) и присылает клиенту в чат; копия уходит вам. Телефон/контакты в КП: переменная `CONTACT_TEXT` в `.env` (необязательно). Тексты описаний лежат в `specs()` в `bot/pricing.py` и в `specs` в `index.html`.

## Важно
- Если @calcgidrok_bot уже где-то запущен (другой скрипт, n8n, Make), остановите его: два обработчика одного бота мешают друг другу, а polling снимает webhook.
- Цены и наценка 25% лежат в двух местах: блок `PRICING` в `webapp/index.html` и `bot/pricing.py`. Меняйте оба.
- `.env` не коммитьте в git.
