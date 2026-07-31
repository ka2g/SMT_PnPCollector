@echo off
REM Windows 7 Pro (ASM B PC) — exe 대신 소스 실행
REM 사전 설치:
REM   1) KB2999226 (Universal CRT) + VC++ 2015-2022 x64
REM   2) Python 3.8.10 (64bit) — python.org
cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
  echo Python 3.8 이 설치되어 있지 않습니다.
  echo https://www.python.org/downloads/release/python-3810/
  pause
  exit /b 1
)

python -c "import sys; exit(0 if sys.version_info[:2]==(3,8) else 1)" 2>nul
if errorlevel 1 (
  echo 경고: Python 3.8 이 아닙니다. Win7 에서는 3.8.10 권장.
)

echo 패키지 설치/확인 중...
python -m pip install -q -r requirements-win7.txt
if errorlevel 1 (
  echo pip install 실패
  pause
  exit /b 1
)

echo SMT PnP Collector 시작...
python app.py
