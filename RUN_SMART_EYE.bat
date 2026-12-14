@echo off
setlocal EnableExtensions EnableDelayedExpansion
title SMART EYE 2.0 - full system
cd /d "%~dp0"
set "ROOT=%~dp0"
set "APPDIR=%ROOT%05_Ibrahim_Desktop_App"
set "BACKEND=%ROOT%03_Mariam_Evaluation_Backend\backend"
set "BVENV=%LOCALAPPDATA%\SMART_EYE_backend_venv"
set "DRIVE_URL=https://drive.google.com/drive/folders/17z7Z0xPAfU1jvcnQjIx3cagHach-XGXp"

echo ============================================================
echo   SMART EYE 2.0 - backend (model) + desktop app + hologram
echo ============================================================

rem ---------- 1. Python 3.10 - 3.13 (TensorFlow has no wheels for newer versions) ----------
set "BASE="
for %%V in (3.12 3.11 3.13 3.10) do if not defined BASE (py -%%V -c "import sys" >nul 2>&1 && set "BASE=py -%%V")
if not defined BASE (
  echo [....] Python 3.12 not found - installing it with winget ...
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  py -3.12 -c "import sys" >nul 2>&1 && set "BASE=py -3.12"
)
if not defined BASE (
  echo [ERROR] Could not find or install Python 3.12.
  echo         Install it from https://www.python.org/downloads/release/python-3128/ then run this file again.
  goto :fail
)
echo [ OK ] Python: !BASE!

rem ---------- 2. model file (109 MB, not in Git - downloaded from Google Drive) ----------
if not exist "%BACKEND%\smart_eye_model.keras" if exist "%USERPROFILE%\Downloads\smart_eye_model.keras" copy /y "%USERPROFILE%\Downloads\smart_eye_model.keras" "%BACKEND%\" >nul
if not exist "%BACKEND%\smart_eye_model.keras" (
  for %%Z in ("%USERPROFILE%\Downloads\backend*.zip") do if not exist "%BACKEND%\smart_eye_model.keras" (
    echo [....] Extracting %%~nxZ ...
    powershell -NoProfile -Command "Expand-Archive -LiteralPath '%%~fZ' -DestinationPath '%ROOT%_backend_tmp' -Force"
    for /r "%ROOT%_backend_tmp" %%F in (smart_eye_model.keras) do if exist "%%F" if not exist "%BACKEND%\smart_eye_model.keras" (
      copy /y "%%F" "%BACKEND%\" >nul
    )
    rmdir /s /q "%ROOT%_backend_tmp" 2>nul
  )
)
if not exist "%BACKEND%\smart_eye_model.keras" (
  echo [ERROR] smart_eye_model.keras is missing from 03_Mariam_Evaluation_Backend\backend.
  echo         Opening the Google Drive folder: download smart_eye_model.keras or the whole "backend" folder.
  echo         Leave it in Downloads and run this file again.
  start "" "%DRIVE_URL%"
  goto :fail
)
echo [ OK ] Backend folder and model found.

rem ---------- 3. backend environment (first time only) ----------
if not exist "%BVENV%\Scripts\python.exe" (
  echo [....] Creating the backend environment ...
  !BASE! -m venv "%BVENV%" || goto :fail
)
"%BVENV%\Scripts\python.exe" -c "import tensorflow, fastapi, uvicorn, cv2, multipart" >nul 2>&1
if errorlevel 1 (
  echo [....] Installing TensorFlow and the API libraries - first time about 600 MB ...
  "%BVENV%\Scripts\python.exe" -m pip install --upgrade pip
  "%BVENV%\Scripts\python.exe" -m pip install -r "%BACKEND%\requirements.txt"
  if errorlevel 1 (
    echo [WARN] Exact TensorFlow version not available - installing the latest TensorFlow 2.x ...
    "%BVENV%\Scripts\python.exe" -m pip install "tensorflow<3" fastapi uvicorn python-multipart pillow numpy opencv-python-headless || goto :fail
  )
)
echo [ OK ] Backend libraries ready.

rem ---------- 4. start the backend in its own window and wait for /health ----------
powershell -NoProfile -Command "try{(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health -TimeoutSec 2) | Out-Null; exit 0}catch{exit 1}"
if errorlevel 1 (
  echo [....] Starting the backend - loading the model takes up to a minute ...
  start "SMART EYE backend - keep this window open" /d "%BACKEND%" "%BVENV%\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8000
  powershell -NoProfile -Command "for($i=0;$i -lt 180;$i++){try{(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health -TimeoutSec 2) | Out-Null; exit 0}catch{Start-Sleep 1}}; exit 1"
  if errorlevel 1 (
    echo [ERROR] The backend did not start. Read the error in the "SMART EYE backend" window.
    goto :fail
  )
)
echo [ OK ] Backend running: http://127.0.0.1:8000/docs

rem ---------- 5. desktop app settings (.env) - the API key is never touched ----------
if not exist "%APPDIR%\.env" copy /y "%APPDIR%\.env.example" "%APPDIR%\.env" >nul
powershell -NoProfile -Command "$p='%APPDIR%\.env'; $t=Get-Content -Raw $p; $t=$t -replace '(?m)^INFERENCE_MODE=.*$','INFERENCE_MODE=backend' -replace '(?m)^BACKEND_BASE_URL=.*$','BACKEND_BASE_URL=http://127.0.0.1:8000'; Set-Content -NoNewline -Encoding utf8 $p $t"
findstr /r /c:"^GEMINI_API_KEY=..*" "%APPDIR%\.env" >nul || echo [WARN] GEMINI_API_KEY is empty in 05_Ibrahim_Desktop_App\.env - the assistant will give labelled demo replies until you add it.
if not exist "%APPDIR%\assets\avatar\avatar.glb" echo [WARN] assets\avatar\avatar.glb is missing - get it from Ibrahim for the 3D avatar.

rem ---------- 6. desktop app: setup once, then start ----------
set "SMART_EYE_VENV=%LOCALAPPDATA%\SMART_EYE_2_venv"
if exist "%SMART_EYE_VENV%\Scripts\python.exe" (
  "%SMART_EYE_VENV%\Scripts\python.exe" -c "import sys; raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)" || (
    echo [....] Removing an app environment made with an unsupported Python ...
    rmdir /s /q "%SMART_EYE_VENV%"
  )
)
if not exist "%SMART_EYE_VENV%\Scripts\python.exe" (
  echo [....] First-time setup of the desktop app - several minutes ...
  call "%APPDIR%\SETUP.bat" < nul
  if not exist "%SMART_EYE_VENV%\Scripts\python.exe" goto :fail
)
call "%APPDIR%\START.bat" < nul

echo.
echo ============================================================
echo   Running. Hologram: in the app open Hologram Studio - Enable tablet link,
echo   then scan the QR with the tablet (tablet on the laptop's Mobile hotspot).
echo   To stop: close the app and the "SMART EYE backend" window.
echo ============================================================
pause
endlocal & exit /b 0

:fail
echo.
echo Stopped. Send a photo of this window.
pause
endlocal & exit /b 1
