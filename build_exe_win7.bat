@echo off
REM Windows 7 호환 exe — Python 3.8.10 이 설치된 PC에서만 빌드 가능
REM (Python 3.9+ / 3.13 으로 만든 exe 는 Win7 에서 api-ms-win-core-path 오류)
cd /d "%~dp0"

py -3.8 -c "import sys" 2>nul
if errorlevel 1 (
  echo Python 3.8 이 없습니다. python.org 에서 3.8.10 설치 후 다시 실행하세요.
  echo Win7 PC 에서는 run_on_win7.bat 으로 소스 실행을 사용하세요.
  pause
  exit /b 1
)

py -3.8 -m pip install -q pyinstaller pystray pillow -r requirements-win7.txt
py -3.8 -m PyInstaller --noconfirm --onefile --windowed --name SMT_PnP_Collector_Win7 ^
  --collect-all openpyxl ^
  --hidden-import=pandas ^
  --hidden-import=pyarrow ^
  --hidden-import=openpyxl ^
  --hidden-import=pystray ^
  --hidden-import=PIL ^
  --hidden-import=PIL.Image ^
  --hidden-import=PIL.ImageDraw ^
  app.py

echo.
echo 결과: dist\SMT_PnP_Collector_Win7.exe
echo Win7 에 KB2999226 + VC++ 2015-2022 x64 설치 필요
pause
