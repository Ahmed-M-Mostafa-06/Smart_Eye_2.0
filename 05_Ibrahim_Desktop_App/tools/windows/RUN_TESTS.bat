@echo off
setlocal EnableExtensions
title SMART EYE 2.0 - tests
cd /d "%~dp0..\.."
call "%~dp0_env.bat"
if not exist "%SE_PY%" (
  echo [FAIL] Run SETUP.bat first.
  pause
  exit /b 1
)
set "REPORT=%LOCALAPPDATA%\SMART_EYE_2\logs\test_report.txt"
if not exist "%LOCALAPPDATA%\SMART_EYE_2\logs" mkdir "%LOCALAPPDATA%\SMART_EYE_2\logs"
echo Running the full test suite (about 5-10 minutes). Do not close this window.
echo The tests start and stop their own copy of the app with a separate data folder;
echo your settings, calibration and pairing are not touched.
"%SE_PY%" -m pytest -q -p no:cacheprovider > "%REPORT%" 2>&1
set "RC=%ERRORLEVEL%"
powershell -NoProfile -Command "Get-Content -Tail 25 -LiteralPath $env:REPORT"
echo.
if "%RC%"=="0" (echo ALL TESTS PASSED) else (echo SOME TESTS FAILED - send this file: "%REPORT%")
echo Full report: "%REPORT%"
pause
endlocal & exit /b %RC%
