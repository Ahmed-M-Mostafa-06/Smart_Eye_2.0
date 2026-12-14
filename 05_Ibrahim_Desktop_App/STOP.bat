@echo off
setlocal EnableExtensions
title SMART EYE 2.0 - STOP
cd /d "%~dp0"
call "%~dp0tools\windows\_env.bat"

echo ============================================================
echo   SMART EYE 2.0 - stopping
echo ============================================================
if not exist "%SE_PY%" (
  echo [ERROR] Python environment not found: "%SMART_EYE_VENV%"
  goto :fail
)

rem Graceful shutdown of THIS app only: verified by PID file, process start time,
rem interpreter path and project folder. Other Python programs are never touched.
"%SE_PY%" "%~dp0tools\smarteye_ctl.py" stop
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" goto :ok
if "%RC%"=="2" goto :ok
if not "%RC%"=="3" goto :fail

echo.
echo The app did not close by itself. It may be busy or frozen.
choice /c YN /m "End ONLY the verified SMART EYE 2.0 process now"
if errorlevel 2 goto :fail
"%SE_PY%" "%~dp0tools\smarteye_ctl.py" stop --force --timeout 5
if errorlevel 1 goto :fail

:ok
timeout /t 4 >nul
endlocal & exit /b 0

:fail
echo.
echo Logs: "%LOCALAPPDATA%\SMART_EYE_2\logs"
pause
endlocal & exit /b 1
