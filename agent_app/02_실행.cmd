@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 먼저 01_설치.cmd 를 실행해 주세요.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.server
