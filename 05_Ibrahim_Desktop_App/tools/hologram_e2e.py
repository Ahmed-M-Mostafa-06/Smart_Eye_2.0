"""End-to-end test of the H1 hologram display system with a real browser.

Starts the real display server bound to the LAN, opens the display page in
headless Chromium emulating the Galaxy Tab A7 10.4 (1333x800 CSS px @ DPR 1.5
= 2000x1200 physical, touch, Android Chrome UA) through the machine's LAN IP,
then drives the app and checks what the "tablet" shows.

    python tools/hologram_e2e.py [screenshot_dir]

Requires: pip install playwright && python -m playwright install chromium
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

TAB_A7_UA = ("Mozilla/5.0 (Linux; Android 12; SM-T500) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/131.0.0.0 Safari/537.36")


def run(out_dir: Path | None = None) -> dict:
    from playwright.sync_api import sync_playwright

    from config.settings import load_settings
    from core.app_state import AppPhase, AppState, AssistantState
    from hologram.calibration import CalibrationStore
    from hologram.link import HologramLink
    from hologram.network import lan_addresses
    from integration.mock_service import MockAnalysisService, ensure_demo_image

    app = QApplication.instance() or QApplication(sys.argv[:1])
    tmp = Path(tempfile.mkdtemp(prefix="smarteye_e2e_"))
    os.environ["SESSIONS_DIR"] = str(tmp / "sessions")
    settings = load_settings()
    contract = settings.load_model_contract()
    state = AppState(settings, contract, MockAnalysisService(contract, delay_s=0.6))
    cal_path = tmp / "cal.json"
    link = HologramLink(state, CalibrationStore(cal_path), pairing_path=tmp / "pair.json",
                        http_port=18765, ws_port=18766)
    checks: dict[str, bool] = {}
    notes: dict[str, object] = {}

    def pump(sec: float = 0.25) -> None:
        end = time.monotonic() + sec
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    def check(name: str, cond: bool) -> None:
        checks[name] = bool(cond)
        print(("PASS " if cond else "FAIL ") + name)

    assert link.start(lan=True), "server failed to start"
    addrs = lan_addresses()
    host = addrs[0].ip if addrs else "127.0.0.1"
    notes["lan_ip_used"] = host
    url = f"http://{host}:{link.http_port}/display?t={link.token}"
    notes["tablet_url"] = url

    with sync_playwright() as p:
        # A real tablet on the hotspot talks to the laptop directly; strip any proxy settings of the
        # test machine so the browser does the same.
        env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
        browser = p.chromium.launch(env=env, args=["--no-proxy-server", "--use-gl=swiftshader",
                                                   "--enable-webgl", "--ignore-gpu-blocklist"])
        ctx = browser.new_context(viewport={"width": 1333, "height": 800}, device_scale_factor=1.5,
                                  is_mobile=True, has_touch=True, user_agent=TAB_A7_UA)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        def js(expr: str):
            return page.evaluate(expr)

        def settle(sec: float = 0.6) -> None:
            for _ in range(int(sec / 0.05)):
                pump(0.03)
                page.wait_for_timeout(20)

        def shot(name: str) -> None:
            if out_dir:
                page.screenshot(path=str(out_dir / f"{name}.png"))

        # 1 — pairing page over the LAN
        page.goto(url)
        settle(1.5)
        check("page served over LAN IP", js("document.title").startswith("SMART EYE"))
        check("tablet paired (welcome received)", js("window.__smarteye.connected") is True)
        check("server sees one display", len(link.server.displays()) == 1)
        check("webgl available", js("window.__smarteye.webgl") is True)
        shot("01_tablet_start_overlay")
        page.click("#start-btn")
        settle(0.5)
        check("start overlay hidden after tap", js("document.body.classList.contains('started')"))

        # 2 — calibration
        link.set_calibrating(True)
        settle(0.8)
        check("calibration scene shown", js("window.__smarteye.scene") == "calibration")
        check("default mirror applied (flip_h)", "scale(-1, 1)" in js("document.getElementById('design').style.transform"))
        shot("02_calibration_tablet_screen")
        page.click("button[data-act='scale+']")
        page.click("button[data-act='right']")
        settle(0.6)
        check("tablet control updates desktop calibration",
              abs(link.calibration.scale - 1.02) < 1e-6 and link.calibration.offset_x_mm == 1.0)
        check("calibration saved to disk", json.loads(cal_path.read_text())["scale"] == 1.02)
        link.adjust_calibration(rotation=180)
        settle(0.5)
        check("desktop calibration reaches tablet", js("window.__smarteye.cal.rotation") == 180)
        link.adjust_calibration(rotation=0, scale=1.0, offset_x_mm=0)
        page.click("button[data-act='done']")
        settle(0.6)
        check("Done on tablet exits calibration", link.calibrating is False)

        # 3 — scenes follow the app (auto)
        state.load_image(ensure_demo_image())
        settle(0.8)
        check("auto: retina after image load", js("window.__smarteye.scene") == "retina")
        shot("03_scene_retina")
        state.run_analysis()
        settle(0.5)
        check("auto: analysis while analyzing", js("window.__smarteye.scene") == "analysis")
        shot("04_scene_analysis")
        deadline = time.monotonic() + 8
        while state.phase is not AppPhase.RESULTS_READY and time.monotonic() < deadline:
            settle(0.2)
        settle(1.2)
        check("auto: results when ready", js("window.__smarteye.scene") == "results")
        sent = js("window.__smarteye.data.scores.map(s => s.score)")
        real = [lp.score for lp in state.session.prediction.labels]
        check("results data identical to session scores", sent == real)
        check("mock flag delivered", js("window.__smarteye.data.is_mock") is True)
        shot("05_scene_results_mock")
        for st, name in ((AssistantState.LISTENING, "06_assistant_listening"),
                         (AssistantState.PROCESSING, "07_assistant_thinking"),
                         (AssistantState.SPEAKING, "08_assistant_speaking")):
            state.set_assistant_state(st)
            settle(0.8)
            shot(name)
        check("auto: assistant scene while speaking", js("window.__smarteye.scene") == "assistant")
        state.set_assistant_state(AssistantState.IDLE)

        # 4 — manual scene + blackout
        link.set_scene_mode("retina")
        settle(0.6)
        check("manual scene override", js("window.__smarteye.scene") == "retina")
        link.set_blackout(True)
        settle(0.6)
        img = page.screenshot()
        from PySide6.QtGui import QImage
        q = QImage.fromData(img)
        lit = sum(1 for x in range(0, q.width(), 20) for y in range(0, q.height(), 20)
                  if q.pixelColor(x, y).lightness() > 8)
        check("blackout is fully black", lit == 0)
        shot("09_blackout")
        link.set_blackout(False)
        link.set_scene_mode("auto")

        # 5 — identify flash
        link.identify()
        settle(0.3)
        check("identify flash visible", js("document.getElementById('flash').classList.contains('on')"))

        # 6 — preview (desktop) shows the same content; viewer view removes the mirror
        prev = ctx.new_page()
        prev.goto(f"http://127.0.0.1:{link.http_port}/display?t={link.token}&preview=1&view=viewer")
        for _ in range(30):
            pump(0.03)
            prev.wait_for_timeout(20)
        check("preview connected as preview role",
              any(c.role == "preview" for c in link.server.clients.values() if c.authed))
        check("preview shows same scene", prev.evaluate("window.__smarteye.scene") == js("window.__smarteye.scene"))
        check("viewer view has no mirror transform",
              prev.evaluate("document.getElementById('design').style.transform") == "none")
        check("previews are not counted as tablets", len(link.server.displays()) == 1)
        prev.close()

        # 7 — wrong token is rejected
        bad = ctx.new_page()
        bad.goto(f"http://{host}:{link.http_port}/display?t=WRONGTOKEN123")
        for _ in range(40):
            pump(0.03)
            bad.wait_for_timeout(20)
        check("wrong token rejected", "rejected" in bad.inner_text("#start-status").lower())
        check("rejected page not counted", len(link.server.displays()) == 1)
        bad.close()

        check("no JavaScript errors", not errors)
        notes["js_errors"] = errors[:5]

        # 8 — drop + automatic reconnection (connection-refused errors are expected here)
        link.stop()
        settle(1.0)
        check("tablet notices disconnection", js("window.__smarteye.connected") is False)
        link.start(lan=True)
        deadline = time.monotonic() + 10
        while not js("window.__smarteye.connected") and time.monotonic() < deadline:
            settle(0.2)
        check("tablet reconnects automatically", js("window.__smarteye.connected") is True)
        settle(0.5)
        notes["rtt_ms"] = [c.rtt_ms for c in link.server.displays()]
        notes["fps_reported"] = js("window.__smarteye.fps")
        browser.close()

    link.stop()
    return {"checks": checks, "notes": notes, "passed": all(checks.values())}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "h1_screens"
    out.mkdir(parents=True, exist_ok=True)
    res = run(out)
    print(json.dumps(res["notes"], indent=2))
    print(f"\n{sum(res['checks'].values())}/{len(res['checks'])} checks passed")
    raise SystemExit(0 if res["passed"] else 1)
