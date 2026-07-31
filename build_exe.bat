@echo off
REM A PC exe 빌드 (PyInstaller) + 트레이 helper
cd /d "%~dp0"

echo [1/2] Building tray helper...
call "%~dp0node-b\tray-helper\build-tray.bat"
if errorlevel 1 (
  echo Tray build failed
  pause
  exit /b 1
)

REM build-tray.bat 이 cwd 를 바꿔 둠 → 프로젝트 루트로 복귀
cd /d "%~dp0"

echo [2/2] PyInstaller SMT_PnP_Collector.exe...
python -m pip install -q pyinstaller pillow
python -m PyInstaller --noconfirm --onefile --windowed --name SMT_PnP_Collector ^
  --collect-all openpyxl ^
  --hidden-import=pandas ^
  --hidden-import=pyarrow ^
  --hidden-import=openpyxl ^
  --hidden-import=PIL ^
  --hidden-import=PIL.Image ^
  --hidden-import=PIL.ImageDraw ^
  "%~dp0app.py"
if errorlevel 1 (
  pause
  exit /b 1
)

copy /Y "%~dp0node-b\tray-helper\collector-tray.exe" "%~dp0dist\collector-tray.exe" >nul
copy /Y "%~dp0node-b\tray-helper\collector-tray.exe" "%~dp0dist\collector-b-tray.exe" >nul

echo.
echo 결과: dist\SMT_PnP_Collector.exe  (A PC / 한화)
echo       dist\collector-tray.exe     (트레이 — exe 옆에 필수)
echo ※ Windows 7 에서는 실행 불가 (Python 3.13 빌드)
echo    Win7 ASM PC: build_collector_b.bat
echo A 배포: SMT_PnP_Collector.exe + collector-tray.exe + config.json + archive\partmaster.csv
pause
