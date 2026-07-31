@echo off
REM Win7: ConvertFrom-Json 없음 → BOM 제거만 안내
cd /d "%~dp0"
echo === config.json check (Win7) ===
echo.
if not exist config.json (
  echo [FAIL] config.json missing
  pause
  exit /b 1
)

cscript //nologo "%~dp0strip-config-bom.vbs"
if errorlevel 1 (
  echo [FAIL] could not normalize config.json
  pause
  exit /b 1
)

echo.
echo Paths look OK if notepad shows:
echo   "\\\\172.22.100.200\\EX Report"
echo   "\\\\10.201.216.101\\생산부\\..."
echo.
echo Next: run-collector-b.bat --once
pause
