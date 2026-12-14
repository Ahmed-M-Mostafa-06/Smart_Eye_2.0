"""Qt WebEngine setup for the hologram preview (must run BEFORE QApplication exists).

* ``--ignore-gpu-blocklist`` keeps WebGL on laptops whose GPU Chromium blocklists.
* ``SMART_EYE_SOFTWARE_GL=1`` forces the SwiftShader software renderer (headless CI / no GPU).
* ``SMART_EYE_NO_WEBENGINE=1`` disables the embedded preview (falls back to a status panel).
"""

from __future__ import annotations

import os
import sys

_AVAILABLE: bool | None = None


def prepare() -> bool:
    """Configure Chromium flags and import QtWebEngine early. Returns availability."""
    global _AVAILABLE
    if _AVAILABLE is not None:
        return _AVAILABLE
    if os.getenv("SMART_EYE_NO_WEBENGINE") == "1":
        _AVAILABLE = False
        return False
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
    wanted = ["--ignore-gpu-blocklist"]
    if os.getenv("SMART_EYE_SOFTWARE_GL") == "1":
        wanted += ["--use-gl=angle", "--use-angle=swiftshader"]
    if sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0:
        wanted.append("--no-sandbox")  # Chromium refuses to sandbox as root (containers)
    for f in wanted:
        if f not in flags:
            flags.append(f)
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(flags)
    try:
        from PySide6.QtCore import QCoreApplication, Qt
        from PySide6 import QtWebEngineWidgets  # noqa: F401  (import before QApplication)

        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        _AVAILABLE = True
    except Exception:  # module missing or platform without WebEngine
        _AVAILABLE = False
    return _AVAILABLE


def available() -> bool:
    return bool(_AVAILABLE)
