@echo off
setlocal EnableExtensions
title SMART EYE 2.0 - START
cd /d "%~dp0"
call "%~dp0tools\windows\_env.bat"

echo ============================================================
echo   SMART EYE 2.0 - starting
echo ============================================================

rem 1. project folder
if not exist "%~dp0main.py" (
  echo [ERROR] main.py was not found in "%~dp0".
  echo         START.bat must stay inside the SMART_EYE_2 project folder.
  goto :fail
)

rem 2. Python environment
if not exist "%SE_PY%" (
  echo [ERROR] Python environment not found:
  echo         "%SMART_EYE_VENV%"
  echo         Run SETUP.bat once, then START.bat again.
  goto :fail
)

rem 3. activate it
call "%SMART_EYE_VENV%\Scripts\activate.bat"
if errorlevel 1 (
  echo [ERROR] Could not activate "%SMART_EYE_VENV%".
  goto :fail
)

rem 4. libraries + project files + writable data folder (quick check, no secrets printed)
"%SE_PY%" "%~dp0tools\check_system.py" --quick > "%TEMP%\smarteye_quickcheck.txt" 2>&1
if errorlevel 1 (
  type "%TEMP%\smarteye_quickcheck.txt"
  echo.
  echo [ERROR] Something required is missing. Run SETUP.bat, then try again.
  goto :fail
)
echo [ OK ] Python, libraries, project files and data folder are ready.

rem 5. .env (never printed). Mock mode works without a key.
if not exist "%~dp0.env" if exist "%~dp0.env.example" (
  copy /y "%~dp0.env.example" "%~dp0.env" >nul
  echo [INFO] Created .env from .env.example. Add GEMINI_API_KEY there to enable Gemini.
)

rem 6-8. data folders, single-instance check, start main.py (details in tools\smarteye_ctl.py)
"%SE_PY%" "%~dp0tools\smarteye_ctl.py" start
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" goto :ok
if "%RC%"=="2" goto :ok
goto :fail

:ok
echo.
echo This window closes in a few seconds. The app keeps running.
timeout /t 6 >nul
endlocal & exit /b 0

:fail
echo.
echo SMART EYE 2.0 did not start. Read the message above.
echo Logs: "%LOCALAPPDATA%\SMART_EYE_2\logs"
pause
endlocal & exit /b 1
