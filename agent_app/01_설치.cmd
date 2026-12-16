@echo off
cd /d "%~dp0"
echo [LAND3 Agent Studio] Installing...
if not exist ".venv\Scripts\python.exe" python -m venv .venv
".venv\Scripts\pip.exe" install -q --upgrade pip
".venv\Scripts\pip.exe" install -q -r requirements.txt
echo Done! Now run 02_??.cmd
pause
