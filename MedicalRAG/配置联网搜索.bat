@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 请先运行 setup.bat 安装环境。
  pause
  exit /b 1
)
set PYTHONUTF8=1
".venv\Scripts\python.exe" scripts\configure_search.py
if errorlevel 1 (
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\stop_demo.ps1
call start.bat
