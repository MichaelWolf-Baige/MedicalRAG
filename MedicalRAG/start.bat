@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
echo.
echo Medical RAG - http://127.0.0.1:8000
echo Keep this window open. Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" scripts\run.py
pause
