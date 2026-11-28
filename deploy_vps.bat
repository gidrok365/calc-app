@echo off
chcp 65001 >nul
cd /d "%~dp0"
set HOST=ubuntu@159.173.142.18
set URL=https://raw.githubusercontent.com/gidrok365/calc-app/main/deploy/install.sh

echo ============================================
echo  Ustanovka bota na server %HOST%
echo  Esli sprosit password - vvedite parol ot servera (iz pisma OVH).
echo  Parol pri vvode NE vidno - eto normalno, prosto vvedite i Enter.
echo ============================================
echo.

where ssh >nul 2>nul
if errorlevel 1 (
  echo SSH ne nayden. Windows 10/11: Parametry - Prilozheniya - Dop. komponenty - "Klient OpenSSH".
  pause
  exit /b 1
)

if exist bot\.env (
  echo Kopiruyu nastroyki bota ^(token, chat id^) na server...
  scp -o StrictHostKeyChecking=accept-new bot\.env %HOST%:/tmp/bot.env
)

echo.
echo Zapuskayu ustanovku na servere...
ssh -t -o StrictHostKeyChecking=accept-new %HOST% "curl -fsSL %URL% | sudo bash; rm -f /tmp/bot.env"

echo.
echo ============================================
echo  Gotovo. Sdelayte skrinshot etogo okna i prishlite v chat.
echo  Okno start.bat (esli otkryto) - ZAKROYTE.
echo ============================================
pause
