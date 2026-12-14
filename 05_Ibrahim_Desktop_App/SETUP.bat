@echo off
setlocal EnableExtensions EnableDelayedExpansion
title SMART EYE 2.0 - SETUP
cd /d "%~dp0"
call "%~dp0tools\windows\_env.bat"

echo ============================================================
echo   SMART EYE 2.0 - first-time setup
echo   (run again only after requirements-windows.txt changes)
echo ============================================================
echo Environment: "%SMART_EYE_VENV%"
echo.

rem 1. reuse the existing environment if its Python is 3.10 - 3.13
if exist "%SE_PY%" (
  "%SE_PY%" -c "import sys; raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)"
  if errorlevel 1 (
    echo [WARN] The existing environment uses an unsupported Python version.
    echo        Delete "%SMART_EYE_VENV%" and run SETUP.bat again.
    goto :fail
  )
  echo [ OK ] Reusing the existing environment.
  goto :install
)

rem 2. otherwise create it with an installed Python 3.11 / 3.12 / 3.13 / 3.10
set "BASE="
for %%V in (3.11 3.12 3.13 3.10) do (
  if not defined BASE (
    py -%%V -c "import sys" >nul 2>&1 && set "BASE=py -%%V"
  )
)
if not defined BASE (
  python -c "import sys; raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>&1 && set "BASE=python"
)
if not defined BASE (
  echo [ERROR] Python 3.10 - 3.13 was not found. Install Python 3.11 from python.org
  echo         ^(tick "Add python.exe to PATH"^), then run SETUP.bat again.
  goto :fail
)
echo [....] Creating the environment with: !BASE!
!BASE! -m venv "%SMART_EYE_VENV%"
if errorlevel 1 (
  echo [ERROR] Could not create "%SMART_EYE_VENV%".
  goto :fail
)

:install
echo [....] Installing the libraries (first time: about 1 GB download, several minutes) ...
"%SE_PY%" -m pip install --upgrade pip
if errorlevel 1 goto :pipfail
"%SE_PY%" -m pip install -r "%~dp0requirements-windows.txt"
if errorlevel 1 goto :pipfail

rem .env from the template (secrets are typed by you, never by this script)
if not exist "%~dp0.env" if exist "%~dp0.env.example" (
  copy /y "%~dp0.env.example" "%~dp0.env" >nul
  echo [INFO] Created .env - open it and add GEMINI_API_KEY if you want Gemini answers.
)

echo.
"%SE_PY%" "%~dp0tools\check_system.py"
if errorlevel 1 goto :fail
echo.
echo Setup finished. From now on just double-click START.bat.
pause
endlocal & exit /b 0

:pipfail
echo [ERROR] pip could not install the libraries. Check the internet connection and run SETUP.bat again.
:fail
pause
endlocal & exit /b 1
