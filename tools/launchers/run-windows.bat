@echo off
rem Schengen Roaming (Python edition) - creates a private venv, installs Flask, starts the app and opens the browser.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv (%PY% -m venv .venv || goto :err)
.venv\Scripts\python -m pip install -q -r requirements.txt || goto :err
start "" http://localhost:8000
.venv\Scripts\python app.py
goto :eof
:err
echo Python 3.10+ is required: https://www.python.org/downloads/
pause
