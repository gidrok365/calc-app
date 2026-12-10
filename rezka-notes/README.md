# REZKA Notes

Telegram-бот: присылаешь музыку (mp3/wav/ogg/голосовое) — получаешь ноты (PDF + MIDI), тональность и темп.
Работает на токене бывшего бота REZKA, ставится в папку rezka на VPS (`rezka/notes-bot`), старый REZKA выключает (останавливает, ничего не удаляет).

Установка на VPS:

    curl -fsSLO https://raw.githubusercontent.com/gidrok365/calc-app/rezka-notes/rezka-notes/install.sh
    sudo bash install.sh

Токен берётся из настроек старого REZKA на сервере. Что выключено — в `notes-bot/stopped-old.txt`.
Транскрипция: Spotify basic-pitch (ONNX) + librosa, нотный набор — LilyPond. Черновая, сверять на слух.
