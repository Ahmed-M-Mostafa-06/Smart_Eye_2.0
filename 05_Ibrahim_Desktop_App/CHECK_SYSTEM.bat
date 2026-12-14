@echo off
setlocal EnableExtensions
title SMART EYE 2.0 - CHECK SYSTEM
cd /d "%~dp0"
call "%~dp0tools\windows\_env.bat"
if not exist "%SE_PY%" (
  echo [FAIL] Python environment not found: "%SMART_EYE_VENV%"
  echo        Run SETUP.bat first.
  pause
  exit /b 1
)
"%SE_PY%" "%~dp0tools\check_system.py"
set "RC=%ERRORLEVEL%"
echo.
"%SE_PY%" "%~dp0tools\smarteye_ctl.py" status
echo.
pause
endlocal & exit /b %RC%
