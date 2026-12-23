@echo off
setlocal
cd /d "%~dp0"
if not defined DISCORD_CHANNEL set "DISCORD_CHANNEL=Test"

where py >nul 2>nul
if errorlevel 1 (
  echo Python non e' installato. Scaricalo da https://www.python.org/downloads/
  goto fine
)
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 goto errore
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto errore
".venv\Scripts\python.exe" bot.py
goto fine

:errore
echo Installazione non riuscita. Copia il messaggio qui sopra.

:fine
pause
