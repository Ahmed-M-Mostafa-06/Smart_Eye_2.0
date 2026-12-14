"""Screenshots of Hologram Studio with an emulated Tab A7 connected over the LAN.

    python tools/capture_h1_studio.py [output_dir]
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SMART_EYE_SOFTWARE_GL", "1")
tmp = Path(tempfile.mkdtemp(prefix="smarteye_h1_"))
os.environ.setdefault("SESSIONS_DIR", str(tmp / "sessions"))
os.environ.setdefault("SMART_EYE_CONFIG_DIR", str(tmp / "config"))

from main import create_window, dispose_window  # noqa: E402  (prepares WebEngine first)
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.app_state import AppPhase  # noqa: E402
from integration.mock_service import ensure_demo_image  # noqa: E402
from tools.hologram_e2e import TAB_A7_UA  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "h1_screens"
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    win = create_window(app)
    win.resize(1440, 900)
    win.show()
    h = win.pages["hologram"]

    def pump(sec: float) -> None:
        end = time.monotonic() + sec
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    win.go("hologram")
    pump(1.0)
    h.btn_lan.click()
    pump(0.5)
    url = h.current_url()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
        b = p.chromium.launch(env=env, args=["--no-proxy-server", "--use-gl=swiftshader", "--ignore-gpu-blocklist"])
        ctx = b.new_context(viewport={"width": 1333, "height": 800}, device_scale_factor=1.5, is_mobile=True,
                            has_touch=True, user_agent=TAB_A7_UA)
        tab = ctx.new_page()
        tab.goto(url)

        def both(sec: float) -> None:
            for _ in range(int(sec / 0.05)):
                pump(0.03)
                tab.wait_for_timeout(20)

        both(2.0)
        tab.click("#start-btn")
        both(3.0)   # status + ping reports
        h.btn_cal.click()
        both(2.5)
        win.grab().save(str(out / "10_studio_calibration_tablet_view.png"))
        tab.screenshot(path=str(out / "11_tablet_calibration_controls.png"))
        h.view_seg.set_current("viewer")
        both(2.5)
        win.grab().save(str(out / "12_studio_calibration_viewer_view.png"))
        h.btn_cal.click()
        h.view_seg.set_current("tablet")
        win.state.load_image(ensure_demo_image())
        win.state.run_analysis()
        deadline = time.monotonic() + 10
        while win.state.phase is not AppPhase.RESULTS_READY and time.monotonic() < deadline:
            both(0.2)
        both(3.0)
        win.grab().save(str(out / "13_studio_results_tablet_connected.png"))
        win.go("dashboard")
        both(0.8)
        win.grab().save(str(out / "14_dashboard_hologram_status.png"))
        b.close()
    dispose_window(win)
    print("saved to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
