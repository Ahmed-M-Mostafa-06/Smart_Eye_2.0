"""End-to-end test of the NLP avatar inside the hologram system (emulated Galaxy Tab A7).

    python tools/avatar_e2e.py [screenshot_dir]

Checks the original model's capabilities, full-body framing inside the box's safe area, blinks /
gaze / states, lip-sync (English + Arabic), that the tablet image reflected by the acrylic equals the
Viewer view, performance numbers, and that H1 still works after the avatar was shown.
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

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tools.hologram_e2e import TAB_A7_UA  # noqa: E402

HALF_W, HALF_H, SAFE = 226.8 / 2, 136.1 / 2, 5.0


def silhouette(png: bytes, mirror: bool = False, w: int = 120, h: int = 72) -> list[bool]:
    img = QImage.fromData(png).scaled(w, h)
    if mirror:
        from PySide6.QtCore import Qt
        img = img.flipped(Qt.Orientation.Horizontal) if hasattr(img, "flipped") else img.mirrored(True, False)
    return [img.pixelColor(x, y).lightness() > 18 for y in range(h) for x in range(w)]


def iou(a: list[bool], b: list[bool]) -> float:
    inter = sum(1 for p, q in zip(a, b) if p and q)
    union = sum(1 for p, q in zip(a, b) if p or q)
    return inter / union if union else 0.0


def run(out_dir: Path | None = None) -> dict:
    from playwright.sync_api import sync_playwright

    from config.settings import load_settings
    from core.app_state import AppState, AssistantState
    from hologram.calibration import CalibrationStore
    from hologram.link import HologramLink
    from hologram.network import lan_addresses
    from integration.mock_service import MockAnalysisService, ensure_demo_image

    app = QApplication.instance() or QApplication(sys.argv[:1])
    tmp = Path(tempfile.mkdtemp(prefix="smarteye_avatar_"))
    os.environ["SESSIONS_DIR"] = str(tmp / "sessions")
    settings = load_settings()
    contract = settings.load_model_contract()
    state = AppState(settings, contract, MockAnalysisService(contract, delay_s=0.2))
    link = HologramLink(state, CalibrationStore(tmp / "cal.json"), pairing_path=tmp / "pair.json",
                        http_port=18865, ws_port=18866)
    checks: dict[str, bool] = {}
    notes: dict[str, object] = {}
    events: list[tuple[str, str, str]] = []
    link.speech_event.connect(lambda i, e, d: events.append((i, e, d)))

    def pump(sec: float = 0.2) -> None:
        end = time.monotonic() + sec
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    def check(name: str, cond: bool) -> None:
        checks[name] = bool(cond)
        print(("PASS " if cond else "FAIL ") + name)

    assert link.start(lan=True)
    addrs = lan_addresses()
    host = addrs[0].ip if addrs else "127.0.0.1"
    url = f"http://{host}:{link.http_port}/display?t={link.token}"

    with sync_playwright() as p:
        env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
        browser = p.chromium.launch(env=env, args=["--no-proxy-server", "--use-gl=swiftshader", "--enable-webgl",
                                                   "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport={"width": 1333, "height": 800}, device_scale_factor=1.5, is_mobile=True,
                                  has_touch=True, user_agent=TAB_A7_UA)
        tab = ctx.new_page()
        errors: list[str] = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        def js(expr: str, page=None):  # noqa: ANN001
            return (page or tab).evaluate(expr)

        def settle(sec: float = 0.5, pages=None) -> None:  # noqa: ANN001
            for _ in range(max(1, int(sec / 0.05))):
                pump(0.03)
                for pg in pages or [tab]:
                    pg.wait_for_timeout(15)

        def shot(name: str, page=None) -> bytes:  # noqa: ANN001
            png = (page or tab).screenshot()
            if out_dir:
                (out_dir / f"{name}.png").write_bytes(png)
            return png

        tab.goto(url)
        settle(1.0)
        tab.click("#start-btn")
        deadline = time.monotonic() + 120
        while js("window.__smarteyeAvatarStatus().status") in ("idle", "loading") and time.monotonic() < deadline:
            settle(0.5)
        st = js("window.__smarteyeAvatarStatus()")
        check("original avatar.glb loaded on the tablet", st["status"] == "ready")
        if st["status"] != "ready":
            notes["avatar_error"] = st.get("error")
            browser.close()
            link.stop()
            return {"checks": checks, "notes": notes, "passed": False}
        caps = st["capabilities"]
        notes["capabilities"] = caps
        notes["load_ms_local_swiftshader"] = st["load_ms"]
        check("51 ARKit blendshapes detected", caps["arkitCount"] == 51)
        check("visemes reported honestly (0 in this model)", caps["visemeCount"] == 0)
        check("eye bones + head bone found", caps["hasEyeNodes"] and caps["hasHeadBone"])
        check("T-pose relaxed by the original poseRig", caps["poseApplied"] is True)
        check("no animation clips lost (file has none)", caps["animationClips"] == [])
        tex = caps["textures"]
        check("texture memory reduced at load time", tex["mbAfter"] < tex["mbBefore"])

        # ---- full body framing in the box
        link.set_scene_mode("assistant")
        settle(1.5)
        bb = js("window.__smarteyeAvatarStatus().bbox_mm")
        notes["bbox_mm"] = bb
        check("full body height ≈ 118 mm (uniform scale)", abs(bb["height"] - 118) < 2.5)
        check("head inside the safe area", bb["top"] <= HALF_H - SAFE)
        check("feet inside the safe area", bb["bottom"] >= -HALF_H + SAFE)
        check("arms inside the safe area", bb["left"] >= -HALF_W + SAFE and bb["right"] <= HALF_W - SAFE)
        check("centred horizontally", abs((bb["left"] + bb["right"]) / 2) < 3)
        notes["head_bone_y_mm"] = round(js("""(() => { let h = null; window.__smarteyeAvatar().scene.traverse(o => {
            if (o.isBone && o.name === 'Head') h = o; }); return h.getWorldPosition(h.position.clone()).y; })()"""), 2)
        rendered = js("window.__smarteyeAvatarStatus().rendered")
        notes["rendered"] = rendered
        shot("20_tablet_avatar_idle")

        # ---- idle motion: blinks + gaze over time
        blinks, gazes = [], set()
        for _ in range(45):
            settle(0.2)
            d = js("window.__smarteyeAvatar().debug")
            blinks.append(d["eyeBlinkLeft"])
            gazes.add((round(d["gaze"]["x"], 3), round(d["gaze"]["y"], 3)))
        check("blinking (eyelids close and open)", max(blinks) > 0.6 and min(blinks) < 0.15)
        check("eye movement / gaze changes", len(gazes) >= 4)
        notes["blink_range"] = [round(min(blinks), 3), round(max(blinks), 3)]

        # ---- states
        for s, expect in (("listening", "listening"), ("processing", "thinking"), ("error", "error"),
                          ("speaking", "speaking"), ("idle", "idle")):
            state.set_assistant_state(AssistantState(s))
            settle(1.2)
            d = js("window.__smarteyeAvatar().debug")
            check(f"state {s} → avatar activity {expect}", d["activity"] == expect)
            if s == "error":
                check("error expression visible (brows up, mouth frown)", d["browInnerUp"] > 0.3 and d["mouthFrownLeft"] > 0.15)
                shot("21_tablet_avatar_error")
            if s == "processing":
                shot("22_tablet_avatar_thinking")

        # ---- lip-sync: English and Arabic (timeline from the text, NLP lipsync.js)
        for lang, text in (("en", "Hello, I am the SMART EYE assistant. Your image quality is good."),
                           ("ar", "مرحبا، أنا مساعد سمارت آي. جودة الصورة جيدة.")):
            js("window.__smarteyeAvatar().debug.maxJaw = 0")
            sid, audible = link.speak(text, lang)
            check(f"{lang}: sound routed to the tablet", audible == "display")
            jaw = []
            for _ in range(30):
                settle(0.15)
                jaw.append(js("window.__smarteyeAvatar().debug.jawOpen"))
            evs = [e for e in events if e[0] == sid]
            notes[f"speech_events_{lang}"] = evs
            moved = max(jaw) > 0.12
            failed = any(e[1] == "error" for e in evs)
            notes[f"lips_{lang}"] = "moved" if moved else ("voice failed -> reported as error" if failed else "no movement")
            check(f"{lang}: lips move with the voice, or a voice failure is reported", moved or failed)
            if lang == "en":
                shot("23_tablet_avatar_speaking")
            deadline = time.monotonic() + 25
            while js("window.__smarteyePlayer.playingId") and time.monotonic() < deadline:
                settle(0.3)
            settle(1.0)
            check(f"{lang}: mouth closes when speech ends", js("window.__smarteyeAvatar().debug.jawOpen") < 0.05)
            check(f"{lang}: tablet reported start/end (or a voice warning)",
                  any(e[1] == "start" for e in evs) or any(e[1] in ("warning", "error") for e in evs))
        link.stop_speech()
        settle(0.5)
        # lip-sync mechanics independent of installed voices (silent playback = text timeline)
        for lang, text in (("en", "Hello, I am the SMART EYE assistant."), ("ar", "مرحبا، أنا مساعد سمارت آي.")):
            js("window.__smarteyeAvatar().debug.maxJaw = 0")
            js(f"window.__smarteyePlayer.play({{id: 'mech-{lang}', text: {json.dumps(text)}, lang: '{lang}'}}, {{silent: true}})")
            settle(1.5)
            check(f"{lang}: lip-sync mechanics (NLP lipsync.js timeline)", js("window.__smarteyeAvatar().debug.maxJaw") > 0.12)
            js("window.__smarteyePlayer.stop()")
            settle(0.8)

        # ---- viewer view == tablet image reflected by the acrylic
        state.set_assistant_state(AssistantState.IDLE)
        settle(0.5)
        viewer = ctx.new_page()
        viewer.goto(f"http://127.0.0.1:{link.http_port}/display?t={link.token}&preview=1&view=viewer")
        deadline = time.monotonic() + 120
        while viewer.evaluate("window.__smarteyeAvatarStatus().status") != "ready" and time.monotonic() < deadline:
            settle(0.5, [tab, viewer])
        settle(2.0, [tab, viewer])
        t_png = shot("24_tablet_screen_mirrored")
        v_png = shot("25_viewer_view", viewer)
        score = iou(silhouette(t_png, mirror=True), silhouette(v_png))
        score_wrong = iou(silhouette(t_png, mirror=False), silhouette(v_png))
        notes["mirror_iou"] = round(score, 3)
        notes["no_mirror_iou"] = round(score_wrong, 3)
        check("reflected tablet image matches Viewer view (IoU > 0.8)", score > 0.8)
        hand_js = """(() => { const a = window.__smarteyeAvatar(); let h = null;
            a.scene.traverse(o => { if (o.isBone && o.name === 'LeftHand') h = o; });
            const THREE_V = h.getWorldPosition(h.position.clone()); return THREE_V.x; })()"""
        hand_x_world = viewer.evaluate(hand_js)
        check("avatar faces the viewer (its left hand is on the viewer's right)", hand_x_world > 5)
        check("tablet draws it mirrored for the 45° reflection",
              "scale(-1, 1)" in js("document.getElementById('design').style.transform"))
        notes["left_hand_x_mm"] = round(hand_x_world, 1)
        viewer.close()

        # ---- PC avatar page (AI Assistant): same avatar, silent lip-sync
        pc = ctx.new_page()
        pc.set_viewport_size({"width": 360, "height": 420})
        pc.goto(f"http://127.0.0.1:{link.http_port}/display?t={link.token}&preview=1&view=avatar")
        deadline = time.monotonic() + 120
        while pc.evaluate("window.__smarteyeAvatarStatus().status") != "ready" and time.monotonic() < deadline:
            settle(0.5, [tab, pc])
        settle(1.5, [tab, pc])
        check("PC avatar view connected as 'assistant'",
              any(c.role == "assistant" for c in link.server.clients.values() if c.authed))
        check("PC avatar view always shows the assistant scene", pc.evaluate("window.__smarteye.scene") == "assistant")
        sid, _ = link.speak("Testing the computer avatar.", "en")
        settle(1.0, [tab, pc])
        check("PC avatar lip-syncs silently (sound only on tablet)",
              pc.evaluate("window.__smarteye.speaking && window.__smarteye.speaking.audible") is False)
        if out_dir:
            (out_dir / "26_pc_assistant_avatar.png").write_bytes(pc.screenshot())
        link.stop_speech()
        pc.close()

        # ---- H1 regression after the avatar
        state.load_image(ensure_demo_image())
        link.set_scene_mode("auto")
        settle(1.0)
        check("H1: auto scene still works (retina)", js("window.__smarteye.scene") == "retina")
        link.set_blackout(True)
        settle(0.8)
        q = QImage.fromData(tab.screenshot())
        lit = sum(1 for x in range(0, q.width(), 20) for y in range(0, q.height(), 20) if q.pixelColor(x, y).lightness() > 8)
        check("H1: blackout fully black after the avatar", lit == 0)
        link.set_blackout(False)
        link.set_calibrating(True)
        settle(0.6)
        check("H1: calibration still works", js("window.__smarteye.scene") == "calibration")
        link.set_calibrating(False)
        notes["js_heap_mb"] = round(js("performance.memory ? performance.memory.usedJSHeapSize / 1e6 : -1"), 1)
        relevant = [e for e in errors if "GL Driver" not in e and "ERR_CONNECTION_REFUSED" not in e]
        notes["js_errors"] = relevant[:5]
        check("no JavaScript errors", not relevant)
        browser.close()
    link.stop()
    return {"checks": checks, "notes": notes, "passed": all(checks.values())}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "avatar_screens"
    out.mkdir(parents=True, exist_ok=True)
    res = run(out)
    (out / "avatar_e2e_report.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps(res["notes"], indent=1, ensure_ascii=False, default=str))
    print(f"\n{sum(res['checks'].values())}/{len(res['checks'])} checks passed")
    raise SystemExit(0 if res["passed"] else 1)
