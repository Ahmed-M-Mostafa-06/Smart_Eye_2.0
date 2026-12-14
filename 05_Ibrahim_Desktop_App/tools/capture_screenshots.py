"""Run the real application and save a screenshot of every page/state.

    python tools/capture_screenshots.py [output_dir]

Works headless with QT_QPA_PLATFORM=offscreen.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SESSIONS_DIR", tempfile.mkdtemp(prefix="smarteye_sessions_"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.app_state import AppPhase  # noqa: E402
from integration.mock_service import ensure_demo_image  # noqa: E402
from main import create_window  # noqa: E402


def pump(seconds: float = 0.3) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def wait_until(cond, timeout: float = 10.0) -> None:  # noqa: ANN001
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise TimeoutError("condition not met")
        pump(0.05)


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    win = create_window(app)
    win.resize(1440, 900)
    win.show()
    pump(0.6)
    st = win.state

    def shot(name: str, page: str | None = None, settle: float = 0.6) -> None:
        if page:
            win.go(page)
        pump(settle)
        win.grab().save(str(out / f"{name}.png"))
        print("saved", name)

    shot("01_dashboard_empty", "dashboard")
    st.load_image(ensure_demo_image())
    shot("02_viewer_single", "viewer")
    win.pages["viewer"].mode.set_current("compare")
    shot("03_viewer_side_by_side")
    st.run_analysis()
    pump(0.3)
    shot("04_dashboard_analyzing", "dashboard", 0.2)
    wait_until(lambda: st.phase is AppPhase.RESULTS_READY)
    pump(0.4)
    win.toasts.active and pump(3.5)
    shot("05_dashboard_session", "dashboard")
    shot("06_results", "results")
    v = win.pages["viewer"]
    v.mode.set_current("overlay")
    shot("07_viewer_gradcam_overlay", "viewer")
    v.compare_with.set_current("gradcam")
    v.mode.set_current("compare")
    shot("08_viewer_compare_gradcam")

    a = win.pages["assistant"]
    win.go("assistant")
    a.send("What is the highest score in my result?")
    wait_until(lambda: st.assistant_state.value == "idle", 15)
    a.send("Explain the Grad-CAM heatmap")
    wait_until(lambda: st.assistant_state.value == "speaking", 5)
    pump(0.5)
    shot("09_assistant_speaking", None, 0.1)
    wait_until(lambda: st.assistant_state.value == "idle", 15)
    a.preview_state(type(st.assistant_state)("listening"))
    shot("10_assistant_listening_preview", None, 0.8)

    shot("11_reports", "reports")
    h = win.pages["hologram"]
    shot("12_hologram_results_auto", "hologram", 1.5)
    h.scene_seg.set_current("retina")
    shot("13_hologram_retina", None, 1.0)
    h.scene_seg.set_current("assistant")
    h.mode_seg.set_current("pyramid")
    shot("14_hologram_pyramid_assistant", None, 1.0)
    h.scene_seg.set_current("auto")
    h.mode_seg.set_current("desktop")
    shot("15_settings", "settings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
