"""CHECK_SYSTEM.bat — is this computer ready to run SMART EYE 2.0?

    python tools/check_system.py            # full check
    python tools/check_system.py --quick    # what START.bat needs (fast, no Qt window)

Never prints secrets: the Gemini key is reported only as "present" / "missing".
Exit code 0 = ready, 1 = something required is missing.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata as md
import os
import platform
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import _load_dotenv  # noqa: E402

_load_dotenv()  # .env may set SMART_EYE_DATA_DIR / ports; secrets are never printed
from config.paths import PROJECT_ROOT, app_paths, is_writable  # noqa: E402

# (import name, distribution name, required?)  — the libraries the code really uses
PACKAGES = [
    ("PySide6", "PySide6", True),
    ("PySide6.QtWebEngineWidgets", "PySide6_WebEngine", True),
    ("PySide6.QtWebSockets", "PySide6_Addons", True),
    ("PySide6.QtTextToSpeech", "PySide6_Addons", False),
    ("PySide6.QtMultimedia", "PySide6_Addons", False),
    ("cv2", "opencv-python", True),
    ("numpy", "numpy", True),
    ("PIL", "Pillow", True),
    ("google.genai", "google-genai", True),
    ("dotenv", "python-dotenv", True),
    ("reportlab", "reportlab", True),
    ("arabic_reshaper", "arabic-reshaper", True),
    ("bidi", "python-bidi", True),
    ("segno", "segno", True),
    ("requests", "requests", True),
    ("faster_whisper", "faster-whisper", False),
    ("sounddevice", "sounddevice", False),
    ("onnxruntime", "onnxruntime", False),
    ("pytest", "pytest", False),
    ("pytestqt", "pytest-qt", False),
]
AVATAR_SHA256 = "691a53025ec5b8cef3b0a30915e2ffc5002b23f2a958769ccbb0c4b9e69ab898"
REQUIRED_FILES = ["main.py", "config/model_contract.json", "hologram/web/display.html", "hologram/web/avatar/glbAvatar.js",
                  "hologram/web/three.module.js", "assets/images/demo_fundus_synthetic.png"]

errors: list[str] = []
warnings: list[str] = []


def ok(msg: str) -> None:
    print(f"  [ OK ] {msg}")


def warn(msg: str) -> None:
    warnings.append(msg)
    print(f"  [WARN] {msg}")


def bad(msg: str) -> None:
    errors.append(msg)
    print(f"  [FAIL] {msg}")


def version(dist: str) -> str:
    try:
        return md.version(dist)
    except md.PackageNotFoundError:
        return "?"


def check_python() -> None:
    print("\n[Python]")
    v = sys.version_info
    line = f"Python {platform.python_version()} ({sys.executable})"
    (ok if (3, 10) <= (v.major, v.minor) <= (3, 13) else bad)(line + ("" if (3, 10) <= (v.major, v.minor) <= (3, 13)
                                                                    else " - need 3.10 to 3.13"))
    if sys.prefix == sys.base_prefix:
        warn("Not running inside a virtual environment")
    else:
        ok(f"Virtual environment: {sys.prefix}")


def check_packages() -> None:
    print("\n[Libraries]")
    for mod, dist, required in PACKAGES:
        try:
            importlib.import_module(mod)
            ok(f"{mod:<28} {version(dist)}")
        except Exception as exc:  # noqa: BLE001 — report any import failure (DLL errors included)
            msg = f"{mod:<28} not usable ({type(exc).__name__}: {str(exc)[:90]})"
            if required:
                bad(msg)
            else:
                warn(msg + " - optional")


def check_files() -> None:
    print("\n[Project files]")
    ok(f"Project folder: {PROJECT_ROOT}")
    for rel in REQUIRED_FILES:
        (ok if (PROJECT_ROOT / rel).exists() else bad)(f"{rel}" + ("" if (PROJECT_ROOT / rel).exists() else " missing"))
    glb = PROJECT_ROOT / "assets" / "avatar" / "avatar.glb"
    if not glb.exists():
        bad("assets/avatar/avatar.glb missing - copy the original from the NLP project (see assets/avatar/README.md)")
    else:
        h = hashlib.sha256(glb.read_bytes()).hexdigest()
        if h == AVATAR_SHA256:
            ok(f"avatar.glb original ({glb.stat().st_size:,} bytes, SHA-256 matches)")
        else:
            warn(f"avatar.glb present but differs from the original (SHA-256 {h[:12]}...)")
    if (PROJECT_ROOT / ".git").exists():
        ok(".git present")


def check_env() -> None:
    print("\n[Settings / secrets]")
    from config.settings import load_settings

    env_file = PROJECT_ROOT / ".env"
    data_env = app_paths().root / ".env"
    if env_file.exists() or data_env.exists():
        ok(f".env found: {env_file if env_file.exists() else data_env}")
    else:
        warn(".env not found - SETUP.bat creates it from .env.example (mock mode works without it)")
    s = load_settings()
    if s.gemini_configured:
        ok("GEMINI_API_KEY present (value hidden)")
    else:
        warn("GEMINI_API_KEY missing - the AI Assistant answers with labelled demo replies until you add it")
    ok(f"Inference mode: {s.inference_mode.value}" + ("  (MOCK = clearly labelled demo data)"
                                                      if s.inference_mode.value == "mock" else ""))


def check_data() -> None:
    print("\n[Writable data folder]")
    p = app_paths()
    for d in (p.root, p.logs, p.cache, p.tmp, p.runtime, p.config, p.sessions, p.reports):
        (ok if is_writable(d) else bad)(f"{d}" + ("" if is_writable(d) else " NOT writable"))


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def check_network() -> None:
    print("\n[Hologram link]")
    from tools.smarteye_ctl import status

    running = status()[0] != "stopped"
    for name, default in (("HOLOGRAM_HTTP_PORT", 8765), ("HOLOGRAM_WS_PORT", 8766)):
        port = int(os.getenv(name, str(default)) or default)
        if _port_free(port):
            ok(f"Port {port} free")
        elif running:
            ok(f"Port {port} in use by the running SMART EYE 2.0")
        else:
            bad(f"Port {port} used by another program - close it or change {name} in .env")
    try:
        from hologram.network import lan_addresses

        addrs = lan_addresses()
        ok("Network: " + (", ".join(a.label for a in addrs) if addrs else "no LAN address (USB mode only)"))
    except Exception as exc:  # noqa: BLE001
        warn(f"Network check error: {exc}")
    try:
        from hologram.usb_link import find_adb

        adb = find_adb()
        (ok if adb else warn)(f"adb: {adb}" if adb else "adb not found - needed only for the USB fallback")
    except Exception as exc:  # noqa: BLE001
        warn(f"adb check error: {exc}")


def check_qt_runtime() -> None:
    """Qt / OpenGL / voices / microphones (tools/check_runtime.py) in a separate process,
    so a graphics-driver crash cannot hide the rest of the report."""
    import subprocess

    print("\n[Qt runtime: OpenGL, voices, audio, PDF]")
    try:
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_runtime.py")], capture_output=True,
                           text=True, timeout=90, cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        warn("Qt runtime check timed out")
        return
    for line in (r.stdout or "").splitlines():
        if line.strip():
            print("    " + line)
    if r.returncode != 0:
        warn(f"Qt runtime check ended with code {r.returncode} (graphics driver?) - the app uses software "
             "rendering for previews if needed")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    print("SMART EYE 2.0 - system check")
    check_python()
    check_packages()
    check_files()
    check_data()
    if not a.quick:
        check_env()
        check_network()
        check_qt_runtime()
    print()
    if errors:
        print(f"NOT READY - {len(errors)} problem(s):")
        for e in errors:
            print(f"  - {e}")
        print("Fix: run SETUP.bat (installs the libraries), then CHECK_SYSTEM.bat again.")
        return 1
    print(f"READY ({len(warnings)} warning(s), nothing required is missing)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
