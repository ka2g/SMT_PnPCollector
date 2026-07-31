@echo off
REM Win7 호환 — PowerShell ConvertFrom-Json 불필요
REM config.json 앞 BOM 제거 후 UTF-8(BOM없음)으로 다시 저장
cd /d "%~dp0"

if not exist config.json (
  echo [ERROR] config.json 없음
  pause
  exit /b 1
)

echo Removing UTF-8 BOM from config.json if present...
cscript //nologo "%~dp0strip-config-bom.vbs"
if errorlevel 1 (
  echo BOM strip failed
  pause
  exit /b 1
)

echo.
echo Done. Now run: run-collector-b.bat --once
pause
