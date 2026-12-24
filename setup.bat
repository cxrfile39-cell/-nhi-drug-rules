@echo off
setlocal
set "DIR=%USERPROFILE%\nhi-drug-rules"
where git >nul 2>nul
if errorlevel 1 (
  echo Git for Windows is required. Install it from https://git-scm.com/download/win and run this file again.
  pause
  exit /b 1
)
if not exist "%DIR%\.git" git clone https://github.com/cxrfile39-cell/-nhi-drug-rules.git "%DIR%"
if errorlevel 1 goto fail
powershell -NoProfile -ExecutionPolicy Bypass -File "%DIR%\scripts\update.ps1"
if errorlevel 1 goto fail
powershell -NoProfile -ExecutionPolicy Bypass -File "%DIR%\scripts\register.ps1"
if errorlevel 1 goto fail
echo Done.
pause
exit /b 0
:fail
echo Failed. See the message above.
pause
exit /b 1
