@echo off
cd /d "%~dp0bot"

where python >nul 2>nul
if errorlevel 1 (
  echo Python not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run start.bat again.
  pause
  exit /b 1
)

set NEED=0
if not exist .env set NEED=1
if exist .env (
  findstr /r /c:"^BOT_TOKEN=..*" .env >nul
  if errorlevel 1 set NEED=1
  findstr /r /c:"^ADMIN_CHAT_ID=..*" .env >nul
  if errorlevel 1 set NEED=1
)

if "%NEED%"=="1" (
  echo.
  echo === First run setup ===
  set /p TOKEN=Paste BOT_TOKEN from BotFather and press Enter: 
  set /p CHAT=Paste your chat id from userinfobot and press Enter: 
  (
    echo BOT_TOKEN=%TOKEN%
    echo WEBAPP_URL=https://gidrok365.github.io/calc-app/
    echo ADMIN_CHAT_ID=%CHAT%
  ) > .env
  echo Saved to bot\.env
)

python -m pip install -r requirements.txt
echo.
echo Bot is running. Keep this window open. Press Ctrl+C to stop.
python bot.py
pause
