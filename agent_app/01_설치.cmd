@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [LAND3 Agent Studio] 설치를 시작합니다...
if not exist ".venv" python -m venv .venv
".venv\Scripts\pip.exe" install -q --upgrade pip
".venv\Scripts\pip.exe" install -q -r requirements.txt
echo 설치가 완료되었습니다! 이제 02_실행.cmd 를 실행하세요.
pause
