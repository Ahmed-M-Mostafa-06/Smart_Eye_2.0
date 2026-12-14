import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SMART_EYE_SOFTWARE_GL", "1")   # no GPU in CI: WebGL via SwiftShader
# Tests never touch the real per-user data folder (%LOCALAPPDATA%\SMART_EYE_2).
if "SMART_EYE_DATA_DIR" not in os.environ:
    import tempfile

    os.environ["SMART_EYE_DATA_DIR"] = tempfile.mkdtemp(prefix="smarteye_test_data_")
# Tests never use the real Gemini key from .env (no cost, no flaky network), unless the live
# test is requested explicitly with SMART_EYE_LIVE_GEMINI=1. An empty variable wins over .env.
if os.environ.get("SMART_EYE_LIVE_GEMINI") != "1":
    os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gui import webengine  # noqa: E402

webengine.prepare()  # must run before pytest-qt creates the QApplication


def pytest_sessionfinish(session, exitstatus):
    """Flush pending deletions while QApplication still exists (QtWebEngine shutdown order)."""
    from PySide6.QtCore import QCoreApplication, QEvent
    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()
