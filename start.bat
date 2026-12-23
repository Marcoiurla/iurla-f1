@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Prima installazione, attendi un paio di minuti...
  python -m venv .venv || goto :error
)
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || goto :error
if not defined NO_BROWSER start "" http://127.0.0.1:8080
.venv\Scripts\python -m uvicorn webapp.main:app --host 127.0.0.1 --port 8080
exit /b
:error
echo Installazione non riuscita.
pause
