@echo off
setlocal EnableExtensions
title SMART EYE 2.0 - Gemini diagnostic
cd /d "%~dp0..\.."
call "%~dp0_env.bat"
if not exist "%SE_PY%" (
  echo [FAIL] Run SETUP.bat first.
  pause
  exit /b 1
)
echo Checks DNS, TCP, TLS, API key and model, then sends up to 3 tiny Gemini requests.
echo Your API key is never shown. Report: "%LOCALAPPDATA%\SMART_EYE_2\logs\gemini_diagnostic.txt"
echo.
"%SE_PY%" tools\gemini_diagnose.py
echo.
pause
