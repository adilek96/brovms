@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m uvicorn ai.main:app --host 127.0.0.1 --port 8787
if errorlevel 1 pause
