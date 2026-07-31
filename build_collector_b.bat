@echo off
REM Build Win7 B-role collector (Node 12 / pkg) + tray helper
cd /d "%~dp0"

echo [1/3] Building tray helper (collector-b-tray.exe)...
call "%~dp0node-b\tray-helper\build-tray.bat"
if errorlevel 1 (
  echo Tray build failed
  pause
  exit /b 1
)

cd /d "%~dp0node-b"
echo [2/3] npm install / pkg build...
call npm install
if errorlevel 1 exit /b 1
call npm run build
if errorlevel 1 exit /b 1

echo.
echo [3/3] Done. Deploy from dist\:
echo   SMT_PnP_Collector_B.exe
echo   collector-b-tray.exe
echo   sql-wasm.wasm
echo   start-collector-b-hidden.vbs
echo   config.json
echo   archive\partmaster.csv
pause
