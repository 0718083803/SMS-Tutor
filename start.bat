@echo off
rem SMS Tutor - one-click local launch (CAIMEX-powered, localhost only)
cd /d "%~dp0"

echo Starting SMS Tutor on http://127.0.0.1:8000 ...
start "" http://127.0.0.1:8000
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
