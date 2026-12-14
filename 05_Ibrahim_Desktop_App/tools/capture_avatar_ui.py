"""Screenshots of the AI Assistant page and Hologram Studio with the avatar and a connected tablet.

    python tools/capture_avatar_ui.py [output_dir]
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
tmp = Path(tempfile.mkdtemp(prefix="smarteye_avui_"))
os.environ.setdefault("SESSIONS_DIR", str(tmp / "sessions"))
os.environ.setdefault("SMART_EYE_CONFIG_DIR", str(tmp / "config"))

from main import create_window, dispose_window  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from integration.mock_service import ensure_demo_image  # noqa: E402
from tools.hologram_e2e import TAB_A7_UA  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "avatar_screens"
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    win = create_window(app)
    win.resize(1440, 900)
    win.show()
    h, a = win.pages["hologram"], win.pages["assistant"]

    def pump(sec: float) -> None:
        end = time.monotonic() + sec
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    win.go("hologram")
    pump(1.0)
    h.btn_lan.click()
    pump(0.5)
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
        b = p.chromium.launch(env=env, args=["--no-proxy-server", "--use-gl=swiftshader", "--ignore-gpu-blocklist"])
        ctx = b.new_context(viewport={"width": 1333, "height": 800}, device_scale_factor=1.5, is_mobile=True,
                            has_touch=True, user_agent=TAB_A7_UA)
        tab = ctx.new_page()
        tab.goto(h.current_url())

        def both(sec: float) -> None:
            for _ in range(int(sec / 0.05)):
                pump(0.03)
                tab.wait_for_timeout(15)

        both(1.5)
        tab.click("#start-btn")
        deadline = time.monotonic() + 150
        while (tab.evaluate("window.__smarteyeAvatarStatus().status") != "ready"
               or "display" not in h.link.avatar_status) and time.monotonic() < deadline:
            both(0.5)
        h.scene_seg.set_current("assistant")
        both(8.0)   # PC views load the model too
        h._refresh_avatar()
        win.grab().save(str(out / "40_studio_avatar_preview.png"))
        bar = h.findChildren(type(h.preview_box.parent().parent()))  # noqa: F841
        from PySide6.QtWidgets import QScrollArea
        area = [s for s in h.findChildren(QScrollArea)][0]
        area.verticalScrollBar().setValue(area.verticalScrollBar().maximum() // 2 + 120)
        both(1.0)
        win.grab().save(str(out / "41_studio_avatar_voice_card.png"))
        h.scene_seg.set_current("auto")
        win.state.load_image(ensure_demo_image())
        win.go("assistant")
        both(4.0)
        a.send("What is the highest score in my result?")
        both(2.2)
        win.grab().save(str(out / "42_pc_assistant_avatar.png"))
        b.close()
    dispose_window(win)
    print("saved to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
