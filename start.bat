@echo off
cd /d "%~dp0bot"

where python >nul 2>nul
if errorlevel 1 (
  echo Python not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run start.bat again.
  pause
  exit /b 1
)

if not exist .env copy .env.example .env >nul

findstr /r /c:"^BOT_TOKEN=..*" .env >nul
if errorlevel 1 (
  echo Fill BOT_TOKEN and ADMIN_CHAT_ID in Notepad, save the file and close Notepad.
  notepad .env
)

findstr /r /c:"^BOT_TOKEN=..*" .env >nul
if errorlevel 1 (
  echo BOT_TOKEN is still empty. Run start.bat again.
  pause
  exit /b 1
)

python -m pip install -r requirements.txt
echo.
echo Bot is running. Keep this window open. Press Ctrl+C to stop.
python bot.py
pause
