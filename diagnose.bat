@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment is missing. Run setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\doctor.py
set "doctor_result=%errorlevel%"
pause
exit /b %doctor_result%
