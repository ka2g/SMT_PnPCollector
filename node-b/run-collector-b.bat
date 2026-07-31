@echo off
REM 진단용(콘솔 유지). 평소 실행은 start-collector-b-hidden.vbs 권장.
REM build_collector_b.bat 은 개발 PC에서만 실행 (B PC / Win7 아님)
cd /d "%~dp0"

if exist "SMT_PnP_Collector_ASM.exe" (
  set EXE=SMT_PnP_Collector_ASM.exe
) else if exist "SMT_PnP_Collector_B.exe" (
  set EXE=SMT_PnP_Collector_B.exe
) else (
  echo EXE not found in %~dp0
  pause
  exit /b 1
)

if not exist "sql-wasm.wasm" (
  echo sql-wasm.wasm missing next to exe
  pause
  exit /b 1
)
if not exist "config.json" (
  echo config.json missing next to exe
  pause
  exit /b 1
)
if not exist "collector-b-tray.exe" (
  echo WARNING: collector-b-tray.exe missing — tray icon will not show
  echo Rebuild on dev PC with build_collector_b.bat and copy tray exe too.
)

echo Running %EXE% --console ...
echo Log: %~dp0collector-b.log
echo Crash: %~dp0collector-b-crash.txt
echo Tray err: %~dp0collector-b-tray-error.txt
echo.
"%EXE%" --console %*
echo.
echo Exit code: %ERRORLEVEL%
if exist "collector-b-crash.txt" (
  echo ---- collector-b-crash.txt ----
  type "collector-b-crash.txt"
)
if exist "collector-b-tray-error.txt" (
  echo ---- collector-b-tray-error.txt ----
  type "collector-b-tray-error.txt"
)
pause
