@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run 01_??.cmd first.
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8789"
".venv\Scripts\python.exe" -m app.server --no-browser
