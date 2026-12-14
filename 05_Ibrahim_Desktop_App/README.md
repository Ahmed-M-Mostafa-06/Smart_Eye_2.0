# SMART EYE 2.0 — Desktop App (Assistant · Reports · Hologram)

Owner: **Ibrahim Hany Abdelshafy Dorgham** — Part 5 of the SMART EYE 2.0 team project.

> SMART EYE 2.0 is an educational AI screening prototype, not a medical diagnostic tool. Results are experimental and must be reviewed by a qualified eye-care professional.

## Status

| Phase | State |
|---|---|
| 1 — Inspection & Architecture | ✅ done (see `docs/ARCHITECTURE.md`) |
| 2 — GUI Foundation | ✅ approved · tag `phase2-stable` |
| H1 — Hologram display system (Tab A7 + Pepper's Ghost box) | ✅ done · tag `h1-stable` |
| Avatar — NLP character, full body, voice on the tablet | ✅ done — awaiting test on the real tablet (`docs/AVATAR_TEST_GUIDE.md`) |
| 3–8 | planned |

Inference runs through the team backend (`03_Mariam_Evaluation_Backend/backend`, `INFERENCE_MODE=backend`). `INFERENCE_MODE=mock` gives clearly labelled demo data without the backend.

Notebook: [`Part5_System_Test.ipynb`](Part5_System_Test.ipynb) — end-to-end test of the deployed backend.

## Setup (Windows)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      &:: then put your GEMINI_API_KEY in .env
```

## Run the app

```bat
python main.py
```

Shortcuts: `Ctrl+1…7` switch pages · `Ctrl+O` open an image · mouse wheel zooms the viewer · `Esc` closes hologram fullscreen.

## Hologram box (H1)

The tablet in the Pepper's Ghost box runs the display page served by the app:
Hologram Studio → **Enable tablet link** → scan the QR code with the tablet → tap once for fullscreen.
Step-by-step on-device test: `docs/H1_TEST_GUIDE.md`.

```bat
:: Real-browser end-to-end test (emulated Tab A7 over the LAN) + screenshots
pip install playwright && python -m playwright install chromium
python tools\hologram_e2e.py
```

## Avatar (NLP project character, full body)

Copy the original model once: `copy "F:\nlp\age-emotion-detector-frontend\public\models\avatar.glb" assets\avatar\avatar.glb`
(not in Git — licence). Test on the tablet: `docs/AVATAR_TEST_GUIDE.md`. Size preview: `docs/avatar_screens/`.

```bat
python tools\avatar_e2e.py          :: emulated Tab A7: capabilities, framing, blinks, states, lip-sync, mirror
python tools\avatar_box_preview.py  :: front view with dimensions, side section, 3D box from the viewer
```

## Phase 1 tools

```bat
:: Find the trained model and detect its real format / input shape
python tools\inspect_project.py "C:\path\to\team\repo" --deep --json inspection.json

:: Check OpenGL (hologram), TTS voices, microphones, and Gemini access
python tools\check_runtime.py --gemini

:: Screenshots of every page (headless)
python tools\capture_screenshots.py

:: Tests (150: contracts, GUI pages/buttons, hologram server/protocol/calibration, real-browser E2E)
python -m pytest -q
```

## Rules

- Never commit `.env`, model files, or sessions (already in `.gitignore`).
- `config/model_contract.json` changes only with Ahmed's approval.
- Model scores are displayed exactly as produced; Gemini never alters them.

## Windows

Double-click `SETUP.bat` once, then `START.bat` / `STOP.bat`. Details (in Arabic): `README_WINDOWS.md`.
Writable data (logs, sessions, reports, calibration, pairing) lives in `%LOCALAPPDATA%\SMART_EYE_2`,
never inside the project folder.
