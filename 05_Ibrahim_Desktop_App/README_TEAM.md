# SMART EYE 2.0 — Ibrahim's delivery (AI Assistant · Gemini · PDF Reports · Hologram)

This folder is a clean copy of the project as it runs on Ibrahim's Windows PC (Git branch `gemini-model-switch`,
6 December 2026). It contains no `.env`, no API key, no logs, no session data and no virtual environment.

> SMART EYE 2.0 is an educational AI screening prototype, **not a medical device**.
> **All analysis results in this build are MOCK data**: the trained MobileNetV2 model has not been integrated yet.

## 1. Requirements
- Windows 10/11 64-bit.
- Python 3.11, 64-bit, from python.org. Python 3.10–3.13 also works. Tick "Add python.exe to PATH" when installing.
- Internet access for the first setup (about 1 GB of libraries) and for Gemini.
- Optional: a Samsung Galaxy Tab A7 and the Pepper's Ghost box for the hologram.

## 2. Install (once)
1. Unzip this folder to a **writable** location, for example `C:\SMART_EYE_2`.
   - Avoid read-only drives. A read-only folder caused `WinError 5` during our testing.
2. Double-click `SETUP.bat`.
   - It creates or reuses the environment `%LOCALAPPDATA%\SMART_EYE_2_venv`.
   - It installs the pinned versions from `requirements-windows.txt`.
   - It creates `.env` from `.env.example`.
   - It runs a system check. Wait for `READY`.

## 3. Gemini API key (optional, but needed for real assistant answers)
1. Get a key from Google AI Studio (https://aistudio.google.com/apikey).
2. Open `.env` in Notepad and put it after `GEMINI_API_KEY=`. Never commit `.env` or share the key.
3. Choose the model. Keep exactly one `GEMINI_MODEL` line active:
   ```
   GEMINI_MODEL=gemini-3.5-flash-lite        # worked on 2026-12-06 (≈1 s answers)
   # GEMINI_MODEL=gemini-3.8-flash           # default; returned 504 (overloaded) on 2026-12-06
   GEMINI_TIMEOUT_SECONDS=45
   ```

Without a key, the assistant still works. Its answers are labelled **DEMO REPLY**.

## 4. Run
| File | What it does |
|---|---|
| `START.bat` | Checks Python, the libraries, the project files and the data folder, then starts the app. A second copy is refused. |
| `STOP.bat` | Graceful shutdown of this app only: stops speech, closes the tablet link and the hologram server. It checks the PID before stopping anything. |
| `CHECK_SYSTEM.bat` | Diagnoses Python, libraries, `avatar.glb`, ports 8765/8766, adb and voices. |
| `tools\windows\TEST_GEMINI.bat` | Sends one real Gemini request with your `.env`. The key is never printed. |
| `tools\windows\DIAGNOSE_GEMINI.bat` | Checks DNS, TCP, TLS, the key and the model, and the generation time. |
| `tools\windows\RUN_TESTS.bat` | Runs the full pytest suite. It never uses the real key. |

Everything the app writes goes to `%LOCALAPPDATA%\SMART_EYE_2\` (logs, sessions, calibration, pairing), never into this folder.

## 5. Verify Gemini
Settings → **Test connection** sends one real request. The card should turn **Connected**.

Then ask a question on the **AI Assistant** page. A real answer carries the green label **GEMINI · <model>**. A fallback carries **DEMO REPLY · <reason>**.

## 6. What is real and what is pending
| Part | Status |
|---|---|
| Main GUI: 7 pages, navigation, state, toasts | Implemented and tested |
| AI Assistant: text chat with Gemini, demo fallback, states | Implemented and tested. Real Gemini answers were verified on Windows. |
| Voice output: the avatar speaks through the tablet speaker (browser TTS) with lip-sync | Implemented and tested in browser emulation. **Not yet verified on the real Tab A7.** |
| Voice input (speech-to-text, microphone) | **Not implemented.** The mic button only previews the Listening state. |
| PDF Reports | **Live layout preview and section checklist only.** "Generate PDF" is disabled; the ReportLab engine is still to do. |
| Hologram H1: tablet display, QR pairing, Wi-Fi/USB, calibration, blackout, full-body avatar | Implemented and tested in emulation. **Waiting for the real box and tablet test.** |
| Hologram scenes Retina / Analysis / Results | H1 placeholders. Final scenes come in H2. |
| Retinal model (MobileNetV2) | **Not integrated.** No model file was delivered. `config/model_contract.json` is PENDING (Ahmed). |
| Backend API | Not connected (waiting for Mariam's API documentation). |

## 7. Notes
- `assets/avatar/avatar.glb` is the original MetaPerson avatar from the NLP project. It is licensed: **do not push it to GitHub or publish it.** It is git-ignored on purpose.
- `config/model_contract.json` must not be edited without Ahmed's confirmation. The label order and thresholds are placeholders.
- More documentation is in `docs/`:
  - `ARCHITECTURE.md`
  - `HOLOGRAM_BOX_PLAN.md`
  - `H1_TEST_GUIDE.md`
  - `AVATAR_TEST_GUIDE.md`
  - `README_WINDOWS.md` (Arabic)
