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

if not exist token.txt type nul > token.txt
for %%A in (token.txt) do if %%~zA==0 (
  echo.
  echo Si apre il Blocco note: incolla il token, salva con Ctrl+S e chiudi.
  start "" notepad.exe token.txt
  echo Poi torna qui e premi un tasto.
  pause >nul
)
if not exist chiave-ai.txt (
  type nul > chiave-ai.txt
  echo.
  echo Per il comando !chiedi serve una chiave gratuita di Google Gemini.
  echo Creala su https://aistudio.google.com/apikey
  echo Si apre il Blocco note: incolla la chiave, salva con Ctrl+S e chiudi.
  echo Se non la vuoi ora, chiudi senza scrivere: gli altri comandi funzionano.
  start "" notepad.exe chiave-ai.txt
  echo Poi torna qui e premi un tasto.
  pause >nul
)
".venv\Scripts\python.exe" bot.py
goto fine

:errore
echo Installazione non riuscita. Copia il messaggio qui sopra.

:fine
pause
