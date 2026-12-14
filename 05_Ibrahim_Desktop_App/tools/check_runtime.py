"""PHASE 1 runtime check — run on the machine that will run the demo.

Verifies the pieces that depend on the local computer (GPU/OpenGL for the
hologram, installed TTS voices, microphones) and, optionally, makes ONE real
Gemini request to confirm the API key and model name work.

Usage:
    python tools/check_runtime.py            # offline checks only
    python tools/check_runtime.py --gemini   # + one live Gemini request
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def check_qt() -> None:
    print("\n[Qt]")
    try:
        from PySide6 import QtCore
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication(sys.argv[:1])
        print(f"  PySide6 / Qt {QtCore.qVersion()}  OK")
    except Exception as exc:
        print(f"  PySide6 FAILED: {exc}")
        return

    for mod in ("QtQuick3D", "QtQuickWidgets", "QtPdfWidgets", "QtTextToSpeech", "QtMultimedia"):
        try:
            __import__(f"PySide6.{mod}")
            print(f"  {mod:<16} OK")
        except Exception as exc:
            print(f"  {mod:<16} MISSING ({exc})")

    try:
        from PySide6.QtGui import QOffscreenSurface, QOpenGLContext

        ctx = QOpenGLContext()
        if ctx.create():
            surf = QOffscreenSurface()
            surf.create()
            ctx.makeCurrent(surf)
            f = ctx.format()
            print(f"  OpenGL context    OK (version {f.majorVersion()}.{f.minorVersion()})  -> 3D hologram can run")
            ctx.doneCurrent()
        else:
            print("  OpenGL context    FAILED -> hologram will fall back to 2D")
    except Exception as exc:
        print(f"  OpenGL check error: {exc}")

    try:
        from PySide6.QtTextToSpeech import QTextToSpeech

        engines = QTextToSpeech.availableEngines()
        print(f"  TTS engines: {engines or 'none'}")
        if engines:
            tts = QTextToSpeech()
            voices = tts.availableVoices()
            locales = sorted({v.locale().name() for v in voices})
            print(f"  TTS voices: {len(voices)}  locales: {locales}")
            if not any(l.startswith("ar") for l in locales):
                print("  ! No Arabic voice installed. Windows: Settings > Time & language > Speech > Add voices > Arabic")
    except Exception as exc:
        print(f"  TTS check error: {exc}")

    try:
        from PySide6.QtMultimedia import QMediaDevices

        ins = QMediaDevices.audioInputs()
        outs = QMediaDevices.audioOutputs()
        print(f"  Microphones: {[d.description() for d in ins] or 'none'}")
        print(f"  Speakers:    {[d.description() for d in outs] or 'none'}")
    except Exception as exc:
        print(f"  Audio device check error: {exc}")


def check_pdf_arabic() -> None:
    print("\n[PDF / Arabic]")
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        import reportlab

        shaped = get_display(arabic_reshaper.reshape("تقرير سمارت آي"))
        print(f"  reportlab {reportlab.Version} + arabic shaping OK -> '{shaped}'")
    except Exception as exc:
        print(f"  FAILED: {exc}")


def check_stt() -> None:
    print("\n[Speech-to-Text]")
    try:
        import faster_whisper  # noqa: F401

        print("  faster-whisper installed (model downloads on first use, ~460 MB for 'small')")
    except Exception as exc:
        print(f"  faster-whisper missing: {exc}")


def check_gemini(live: bool) -> None:
    print("\n[Gemini]")
    from config.settings import load_settings

    s = load_settings()
    print(f"  Model name: {s.gemini_model}")
    if not s.gemini_configured:
        print("  GEMINI_API_KEY not set (copy .env.example to .env and add your key)")
        return
    print("  API key: present (value hidden)")
    if not live:
        print("  Run with --gemini to send one test request.")
        return
    from ai.gemini_client import GeminiClient

    r = GeminiClient(s).test_connection()  # never raises, never prints the key
    if r.ok:
        print(f"  Live request OK ({r.model}, {r.latency_ms} ms) -> {r.text[:60]!r}")
    else:
        print(f"  Live request FAILED [{r.status.value}]: {r.message}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gemini", action="store_true", help="send one live Gemini request")
    args = ap.parse_args()
    print(f"Python {sys.version.split()[0]}")
    check_qt()
    check_pdf_arabic()
    check_stt()
    check_gemini(args.gemini)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
