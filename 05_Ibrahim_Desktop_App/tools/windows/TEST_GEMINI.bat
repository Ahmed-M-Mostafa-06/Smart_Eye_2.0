@echo off
setlocal EnableExtensions
title SMART EYE 2.0 - Gemini test
cd /d "%~dp0..\.."
call "%~dp0_env.bat"
if not exist "%SE_PY%" (
  echo [FAIL] Run SETUP.bat first.
  pause
  exit /b 1
)
"%SE_PY%" tools\gemini_check.py
echo.
"%SE_PY%" tools\gemini_check.py --ask "In one sentence: what is a sigmoid score in an image classifier?"
echo.
pause
