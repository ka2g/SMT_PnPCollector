@echo off
REM Build collector-tray.exe (WinForms, no console) for A/B
cd /d "%~dp0"

set CSC=
if exist "%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe" set CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe
if "%CSC%"=="" if exist "%WINDIR%\Microsoft.NET\Framework\v3.5\csc.exe" set CSC=%WINDIR%\Microsoft.NET\Framework\v3.5\csc.exe
if "%CSC%"=="" (
  echo csc.exe not found. Install .NET Framework 3.5/4.x
  exit /b 1
)

"%CSC%" /nologo /target:winexe /optimize+ ^
  /r:System.Windows.Forms.dll /r:System.Drawing.dll ^
  /out:"%~dp0collector-tray.exe" ^
  "%~dp0TrayApp.cs"
if errorlevel 1 exit /b 1

REM B 배포 호환 이름
copy /Y "%~dp0collector-tray.exe" "%~dp0collector-b-tray.exe" >nul
echo Built: %~dp0collector-tray.exe
echo Copied: %~dp0collector-b-tray.exe
