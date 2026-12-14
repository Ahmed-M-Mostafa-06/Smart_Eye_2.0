@rem Shared settings for SETUP / START / STOP / CHECK_SYSTEM. Not meant to be run directly.
@rem The environment lives outside the project so the project folder can stay read-only.
if not defined SMART_EYE_VENV set "SMART_EYE_VENV=%LOCALAPPDATA%\SMART_EYE_2_venv"
set "SE_PY=%SMART_EYE_VENV%\Scripts\python.exe"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE="
