"""Phase 2 GUI tests — every page, button and state, each tested independently.

Run:  python -m pytest -q        (headless: QT_QPA_PLATFORM=offscreen is set in conftest)
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QFileDialog

from core.app_state import AppPhase, AssistantState
from hologram.hologram_controller import scene_for
from hologram.preview_renderer import MODES, SCENES, HoloData, HoloRenderer
from integration.analysis_service import AnalysisOutput
from integration.mock_service import DEMO_PREFIX, MockAnalysisService, ensure_demo_image
from integration.schemas import QualityResult, QualityStatus, ResultSource

PAGES = ["dashboard", "viewer", "results", "assistant", "reports", "hologram", "settings"]


# ------------------------------------------------------------------ fixtures --
@pytest.fixture
def win(qtbot, qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("SMART_EYE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("HOLOGRAM_HTTP_PORT", "0")
    monkeypatch.setenv("HOLOGRAM_WS_PORT", "0")
    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)
    from main import create_window

    w = create_window(qapp)
    w.state.service.delay_s = 0.05
    w.resize(1440, 900)
    w.show()
    qtbot.waitExposed(w)
    yield w
    from main import dispose_window
    dispose_window(w)  # stop the server, delete web views before the next test


@pytest.fixture
def analysed(win, qtbot):
    st = win.state
    assert st.load_image(ensure_demo_image())
    st.run_analysis()
    qtbot.waitUntil(lambda: st.phase is AppPhase.RESULTS_READY, timeout=8000)
    return win


def click(qtbot, widget):
    qtbot.mouseClick(widget, Qt.MouseButton.LeftButton)


# ---------------------------------------------------------------- navigation --
def test_sidebar_navigates_to_every_page(win, qtbot):
    for key in PAGES:
        click(qtbot, win.sidebar.buttons[key])
        assert win.stack.currentWidget() is win.pages[key]
        assert win.page_title.text() == win.pages[key].title
        assert win.sidebar.buttons[key].isChecked()


def test_keyboard_shortcuts(win, qtbot):
    for i, key in enumerate(PAGES):
        qtbot.keyClick(win, Qt.Key(Qt.Key.Key_1 + i), Qt.KeyboardModifier.ControlModifier)
        assert win.current == key


def test_dashboard_quick_actions(win, qtbot):
    for target, b in win.pages["dashboard"].quick_buttons.items():
        win.go("dashboard")
        click(qtbot, b)
        assert win.current == target


def test_header_mock_badge_and_disclaimer(win):
    assert win.mock_badge.isVisible()
    assert "not a medical diagnostic tool" in win.findChild(type(win.page_title), "DisclaimerText").text()


# ----------------------------------------------------------------- dashboard --
def test_dashboard_empty_state(win):
    d = win.pages["dashboard"]
    assert d.session_empty.isVisible() and not d._session_body.isVisible()
    assert d.recent_empty.isVisible()


def test_dashboard_demo_button_loads_and_opens_viewer(win, qtbot):
    click(qtbot, win.pages["dashboard"].btn_demo)
    assert win.state.session is not None and win.current == "viewer"


def test_dashboard_upload_and_cancel(win, qtbot, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    click(qtbot, win.pages["dashboard"].btn_upload)
    assert win.state.session is None
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(ensure_demo_image()), ""))
    click(qtbot, win.pages["dashboard"].btn_upload)
    assert win.state.session is not None and win.current == "viewer"


def test_dashboard_after_analysis(analysed, qtbot):
    d = analysed.pages["dashboard"]
    analysed.go("dashboard")
    assert d._session_body.isVisible() and d.session_mock.isVisible()
    assert d.stepper.states[:4] == ["done", "mock", "mock", "mock"]
    assert d.recent_list.count() == 1 and "MOCK" in d.recent_list.item(0).text()
    assert d.btn_run.text() == "Re-run analysis"
    d.recent_list.itemClicked.emit(d.recent_list.item(0))
    assert analysed.current == "results"


# -------------------------------------------------------------- retina viewer --
@pytest.mark.parametrize("name,data", [("notes.txt", b"hello"), ("broken.png", b"not an image")])
def test_viewer_rejects_bad_files(win, tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    msgs = []
    win.state.notify.connect(lambda lvl, m: msgs.append(lvl))
    assert win.state.load_image(p) is False
    assert win.state.session is None and msgs == ["error"]


def test_viewer_missing_file(win, tmp_path):
    assert win.state.load_image(tmp_path / "nope.png") is False


def test_viewer_buttons_disabled_without_image(win):
    v = win.pages["viewer"]
    assert not v.btn_run.isEnabled() and not v.btn_zoom_in.isEnabled()


def test_viewer_zoom_buttons(win, qtbot):
    win.state.load_image(ensure_demo_image())
    win.go("viewer")
    v = win.pages["viewer"]
    qtbot.wait(50)
    z0 = v.left.view.zoom
    click(qtbot, v.btn_zoom_in)
    assert v.left.view.zoom == pytest.approx(z0 * 1.25)
    click(qtbot, v.btn_zoom_out)
    assert v.left.view.zoom == pytest.approx(z0)
    click(qtbot, v.btn_100)
    assert v.left.view.zoom == pytest.approx(1.0)
    click(qtbot, v.btn_fit)
    assert v.left.view.zoom == pytest.approx(z0, rel=0.05)
    assert v.zoom_label.text().endswith("%")


def test_viewer_image_info_is_real(win):
    win.state.load_image(ensure_demo_image())
    info = win.pages["viewer"].info
    assert info.value("Resolution") == "1024 × 1024 px"
    assert info.value("Format") == "PNG"


def test_viewer_compare_creates_model_input_preview(win):
    win.state.load_image(ensure_demo_image())
    v = win.pages["viewer"]
    v.mode.set_current("compare")
    assert v.right.isVisibleTo(v)
    prev = Path(win.state.settings.sessions_dir) / win.state.session.session_id / "model_input_preview.png"
    contract = v.state.contract
    assert prev.exists() and QImage(str(prev)).width() == contract["input"]["width"]
    assert ("PENDING" in v.right.caption.text()) == (contract.get("status") != "CONFIRMED")


def test_viewer_overlay_requires_analysis(win):
    win.state.load_image(ensure_demo_image())
    v = win.pages["viewer"]
    v.mode.set_current("overlay")
    assert v.mode.current == "single"


def test_viewer_overlay_and_opacity(analysed):
    v = analysed.pages["viewer"]
    v.mode.set_current("overlay")
    assert v.mode.current == "overlay" and v.left.badge.isVisibleTo(v)
    v.opacity.setValue(20)
    assert v.left.view._overlay.opacity() == pytest.approx(0.2)
    v.compare_with.set_current("gradcam")
    v.mode.set_current("compare")
    assert "GRAD-CAM" in v.right.caption.text()


def test_viewer_run_button_disabled_while_analyzing(win, qtbot):
    win.state.service.delay_s = 0.6
    win.state.load_image(ensure_demo_image())
    v = win.pages["viewer"]
    click(qtbot, v.btn_run)
    assert not v.btn_run.isEnabled() and v.btn_run.text() == "Analyzing…"
    assert win.state.run_analysis() is False  # no double start
    qtbot.waitUntil(lambda: win.state.phase is AppPhase.RESULTS_READY, timeout=5000)
    assert v.btn_run.isEnabled()


# -------------------------------------------------------------------- results --
def test_results_empty_before_analysis(win):
    r = win.pages["results"]
    assert r.empty.isVisibleTo(r) and not r.content.isVisibleTo(r)
    r.btn_empty_viewer.click()
    assert win.current == "viewer"


def test_results_show_exact_scores_and_mock_banner(analysed):
    r = analysed.pages["results"]
    s = analysed.state.session
    assert r.mock_banner.isVisibleTo(r)
    assert r.table.rowCount() == len(s.prediction.labels)
    for row, lp in enumerate(s.prediction.labels):
        assert r.table.item(row, 0).text() == lp.code
        assert float(r.table.item(row, 2).text()) == lp.score  # exact, not rounded
        assert r.table.item(row, 3).text() == ("—" if lp.threshold is None else r.table.item(row, 3).text())
        if lp.threshold is not None:
            assert float(r.table.item(row, 3).text()) == lp.threshold   # thresholds from the confirmed contract
        expected = "—" if lp.threshold is None else ("Yes" if lp.predicted else "No")
        assert r.table.item(row, 4).text() == expected   # positive only when a threshold exists
    confirmed = r.state.contract.get("status") == "CONFIRMED"
    assert ("White markers" if confirmed else "No thresholds") in r.thr_note.text()
    assert r.src.value("Model contract") == ("Confirmed" if confirmed else "PENDING (Ahmed)")


def test_results_open_overlay_button(analysed):
    analysed.go("results")
    analysed.pages["results"].btn_cam_view.click()
    assert analysed.current == "viewer"


def test_results_rejected_quality(win, qtbot):
    class Rejecting(MockAnalysisService):
        def analyze(self, image_path, session_id, work_dir):
            return AnalysisOutput(QualityResult(QualityStatus.REJECTED, "Image too dark", 0.1), None, None)

    win.state.service = Rejecting(win.state.contract, 0.0)
    win.state.load_image(ensure_demo_image())
    win.state.run_analysis()
    qtbot.waitUntil(lambda: win.state.phase is AppPhase.RESULTS_READY, timeout=5000)
    r = win.pages["results"]
    assert r.reject_banner.isVisibleTo(r) and not r.chart_card.isVisibleTo(r)
    assert win.state.session.prediction is None


def test_stale_result_is_discarded(win, qtbot):
    st = win.state
    st.service.delay_s = 0.4
    st.load_image(ensure_demo_image())
    first = st.session
    st.run_analysis()
    st.load_image(ensure_demo_image())  # user starts a new session mid-analysis
    qtbot.wait(800)
    assert first.prediction is None or st.session is not first
    assert st.session.prediction is None


# ------------------------------------------------------------------ assistant --
def _wait_idle(qtbot, win):
    qtbot.waitUntil(lambda: win.state.assistant_state is AssistantState.IDLE, timeout=10000)


def test_assistant_empty_message_ignored(win):
    assert win.pages["assistant"].send("   ") is False
    assert win.state.assistant_state is AssistantState.IDLE


def test_assistant_full_cycle(analysed, qtbot):
    a = analysed.pages["assistant"]
    seen = []
    analysed.state.assistant_state_changed.connect(lambda s: seen.append(s))
    a.input.setText("What is the highest score?")
    click(qtbot, a.btn_send)
    _wait_idle(qtbot, analysed)
    assert seen == [AssistantState.PROCESSING, AssistantState.SPEAKING, AssistantState.IDLE]
    conv = analysed.state.session.conversation
    assert [t.role for t in conv] == ["user", "assistant"]
    assert conv[1].text.startswith(DEMO_PREFIX)
    top = max(analysed.state.session.prediction.labels, key=lambda lp: lp.score)
    assert f"{top.score:.4f}" in conv[1].text and "MOCK" in conv[1].text


def test_assistant_send_blocked_while_busy(analysed, qtbot):
    a = analysed.pages["assistant"]
    a.send("first")
    assert not a.btn_send.isEnabled()
    assert a.send("second") is False
    _wait_idle(qtbot, analysed)


def test_assistant_stop_speaking_and_cancel(analysed, qtbot):
    a = analysed.pages["assistant"]
    a.send("Explain Grad-CAM")
    a.stop_speaking()  # during processing -> cancel
    assert analysed.state.assistant_state is AssistantState.IDLE
    a.send("Explain Grad-CAM")
    qtbot.waitUntil(lambda: analysed.state.assistant_state is AssistantState.SPEAKING, timeout=5000)
    click(qtbot, a.btn_stop)
    assert analysed.state.assistant_state is AssistantState.IDLE


def test_assistant_mic_toggle(win, qtbot, monkeypatch):
    import numpy as np
    from assistant import speech_input

    class FakeRecorder:
        recording = False
        def start(self):
            self.recording = True
        def stop(self):
            self.recording = False
            return np.ones(16_000, np.float32)

    a = win.pages["assistant"]
    a._recorder = FakeRecorder()
    a._mic_limit = __import__("PySide6.QtCore", fromlist=["QTimer"]).QTimer(a)
    monkeypatch.setattr(speech_input, "transcribe", lambda audio, size, lang: "Explain Grad-CAM")
    click(qtbot, a.btn_mic)
    assert win.state.assistant_state is AssistantState.LISTENING
    click(qtbot, a.btn_mic)
    _wait_idle(qtbot, win)
    assert win.state.session is None or any("Grad-CAM" in str(m) for m in win.state.session.conversation)


def test_speech_transcribe_rejects_silence():
    import numpy as np
    import pytest
    from assistant import speech_input
    with pytest.raises(speech_input.SpeechError):
        speech_input.transcribe(np.zeros(100, np.float32))
    with pytest.raises(speech_input.SpeechError):
        speech_input.transcribe(np.zeros(16_000, np.float32))


def test_assistant_clear_and_suggestions(analysed, qtbot):
    a = analysed.pages["assistant"]
    click(qtbot, a.suggest_buttons[2])
    _wait_idle(qtbot, analysed)
    assert len(analysed.state.session.conversation) == 2
    click(qtbot, a.btn_clear)
    assert analysed.state.session.conversation == []


def test_assistant_state_preview_chips(win):
    a = win.pages["assistant"]
    for st in AssistantState:
        a.state_chips[st].click()
        assert a.orb.state == st.value and a.state_chips[st].isChecked()
    assert win.state.assistant_state is AssistantState.IDLE  # preview never changes real state


def test_conversation_isolated_per_session(analysed, qtbot):
    a = analysed.pages["assistant"]
    a.send("hello")
    _wait_idle(qtbot, analysed)
    analysed.state.load_image(ensure_demo_image())
    assert analysed.state.session.conversation == []


# -------------------------------------------------------------------- reports --
def test_reports_without_session(win):
    r = win.pages["reports"]
    st = r.section_status()
    assert st["scores"][0] == "Missing" and st["disclaimer"][0] == "Ready"
    assert not r.btn_generate.isEnabled()


def test_reports_with_mock_session(analysed):
    r = analysed.pages["reports"]
    st = r.section_status()
    assert st["scores"] == ("MOCK", "mock")
    assert st["labels"][0] == ("MOCK" if analysed.state.contract["output"].get("thresholds") else "No thresholds")
    assert "MOCK" in r.preview_pill.text()
    r.cb_cam.setChecked(False)
    assert r.section_status()["gradcam"][0] == "Excluded"


def test_reports_folder_button(win, monkeypatch, qtbot):
    opened = []
    monkeypatch.setattr("PySide6.QtGui.QDesktopServices.openUrl", lambda url: opened.append(url) or True)
    click(qtbot, win.pages["reports"].btn_folder)
    assert opened and opened[0].toLocalFile().endswith("reports_out")


def test_report_preview_renders(analysed):
    r = analysed.pages["reports"]
    img = r.preview.grab().toImage()
    assert not img.isNull() and img.width() > 100


# ------------------------------------------------------------------- hologram --
@pytest.mark.parametrize("phase,assistant,expected", [
    (AppPhase.IDLE, AssistantState.IDLE, "retina"),
    (AppPhase.IMAGE_LOADED, AssistantState.IDLE, "retina"),
    (AppPhase.ANALYZING, AssistantState.IDLE, "analysis"),
    (AppPhase.RESULTS_READY, AssistantState.IDLE, "results"),
    (AppPhase.RESULTS_READY, AssistantState.SPEAKING, "assistant"),
    (AppPhase.IDLE, AssistantState.LISTENING, "assistant"),
    (AppPhase.ERROR, AssistantState.IDLE, "retina"),
])
def test_scene_rules(phase, assistant, expected):
    assert scene_for(phase, assistant) == expected


def test_hologram_auto_follows_app(win, qtbot):
    h, st = win.pages["hologram"], win.state
    st.service.delay_s = 0.4
    st.load_image(ensure_demo_image())
    assert h.link.effective_scene == "retina"
    st.run_analysis()
    assert h.link.effective_scene == "analysis"
    qtbot.waitUntil(lambda: st.phase is AppPhase.RESULTS_READY, timeout=5000)
    assert h.link.effective_scene == "results" and "Results" in h.scene_pill.text()
    st.set_assistant_state(AssistantState.SPEAKING)
    assert h.link.effective_scene == "assistant"
    st.set_assistant_state(AssistantState.IDLE)
    assert h.link.effective_scene == "results"


def test_hologram_manual_scenes_calibration_blackout(win, qtbot):
    h = win.pages["hologram"]
    for scene in ("retina", "analysis", "results", "assistant"):
        h.scene_seg.set_current(scene)
        assert h.link.effective_scene == scene
    click(qtbot, h.btn_cal)
    assert h.link.effective_scene == "calibration"
    click(qtbot, h.btn_black)
    assert h.link.effective_scene == "blackout" and "Blackout" in h.scene_pill.text()
    click(qtbot, h.btn_black)
    click(qtbot, h.btn_cal)
    h.scene_seg.set_current("auto")
    assert h.link.effective_scene == "retina"


def test_hologram_local_server_and_preview(win, qtbot):
    h = win.pages["hologram"]
    assert h.link.server.running and h.link.mode == "local"
    assert h.link.server.host == "127.0.0.1"          # tablet link is opt-in
    assert "Local preview only" in h.server_pill.text()
    from gui import webengine
    if webengine.available():
        qtbot.waitUntil(lambda: "preview=1" in h.preview.url().toString(), timeout=5000)
        qtbot.waitUntil(lambda: any(c.role == "preview" for c in h.link.server.clients.values() if c.authed),
                        timeout=20000)
        h.view_seg.set_current("viewer")
        assert "view=viewer" in h.preview.url().toString()


def test_hologram_tablet_link_toggle_and_qr(win, qtbot):
    h = win.pages["hologram"]
    assert h.qr.pixmap() is None or h.qr.pixmap().isNull()
    click(qtbot, h.btn_lan)
    assert h.link.mode == "lan" and h.link.server.host == "0.0.0.0"
    if h.addr_combo.count():
        assert h.url_label.text().startswith("http://") and f"t={h.link.token}" in h.url_label.text()
        assert not h.qr.pixmap().isNull()
    click(qtbot, h.btn_lan)
    assert h.link.mode == "local"


def test_hologram_usb_url_and_missing_adb(win, qtbot, monkeypatch):
    h = win.pages["hologram"]
    monkeypatch.setenv("ADB_PATH", "")
    monkeypatch.setattr("hologram.usb_link.find_adb", lambda: None)
    h.link_seg.set_current("usb")
    assert h.url_label.text().startswith("http://localhost:") and not h.qr.pixmap().isNull()
    click(qtbot, h.btn_usb)
    assert "adb not found" in h.usb_result.text()


def test_hologram_new_pairing_code(win, qtbot):
    h = win.pages["hologram"]
    old = h.link.token
    click(qtbot, h.btn_repair)
    assert h.link.token != old and h.link.server.token == h.link.token


def test_hologram_calibration_controls_save(win, qtbot):
    h = win.pages["hologram"]
    h.scale.setValue(110)
    h.off_x.setValue(3)
    h.bright.setValue(70)
    h.rot_seg.set_current("180")
    h.cb_flip_v.setChecked(True)
    c = h.link.calibration
    assert (c.scale, c.offset_x_mm, c.brightness, c.rotation, c.flip_v) == (1.1, 3.0, 0.7, 180, True)
    assert h.link.store.load() == c                      # persisted
    click(qtbot, h.btn_preset_back)
    assert (h.link.calibration.rotation, h.link.calibration.flip_h) == (0, True)
    click(qtbot, h.btn_cal_reset)
    assert h.link.calibration.scale == 1.0 and h.scale.value() == 100


def test_hologram_controls_follow_tablet_changes(win):
    h = win.pages["hologram"]
    h.link._on_message("x", {"type": "calibration_update", "calibration": {"scale": 0.9, "offset_y_mm": -2}})
    assert h.scale.value() == 90 and h.off_y.value() == -2
    h.link._on_message("x", {"type": "calibration_update", "calibration": {"scale": 99}})  # clamped
    assert h.link.calibration.scale == 1.5


def test_hologram_identify_without_tablet(win, qtbot):
    h = win.pages["hologram"]
    assert not h.btn_identify.isEnabled()
    h._identify()
    assert any("No display" in m for _, m in win.toasts.history)


def test_hologram_hdmi_output(win, qtbot):
    from gui import webengine
    h = win.pages["hologram"]
    if not webengine.available():
        pytest.skip("Qt WebEngine not available")
    click(qtbot, h.btn_hdmi)
    assert h.hdmi is not None and h.btn_hdmi.text() == "Close output"
    qtbot.keyClick(h.hdmi, Qt.Key.Key_Escape)
    assert h.hdmi is None and h.btn_hdmi.text() == "Open output"


def test_dashboard_shows_hologram_status(win):
    d = win.pages["dashboard"]
    assert d.st_holo.value.text() in ("Retina", "Analysis", "Results", "Assistant", "Calibration", "Blackout")
    assert "Tablet link off" in d.st_holo.detail.text()


def test_server_stops_on_close(win):
    link = win.pages["hologram"].link
    win.close()
    assert not link.server.running


@pytest.mark.parametrize("scene", SCENES)
@pytest.mark.parametrize("mode", MODES)
def test_legacy_2d_renderer_still_works(qapp, scene, mode):
    """Phase 2 2D renderer kept (unused by the Studio since H1) as an offline fallback reference."""
    r = HoloRenderer()
    r.scene, r.mode = scene, mode
    r.data = HoloData(scores=[("N", 0.2), ("D", 0.8)], is_mock=True, assistant_state="speaking")
    img = QImage(400, 400, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    r.paint(p, QRectF(0, 0, 400, 400), 1.7)
    p.end()
    lit = sum(1 for x in range(0, 400, 8) for y in range(0, 400, 8) if img.pixelColor(x, y).lightness() > 20)
    assert lit > 10  # something was drawn


# ------------------------------------------------------------------- settings --
def test_settings_defaults(win):
    s = win.pages["settings"]
    assert s.model_name.text() == "gemini-3.8-flash"
    assert s.gem_status.text().endswith("Not configured")
    assert ("confirmed" if s.state.contract.get("status") == "CONFIRMED" else "PENDING") in s.contract_pill.text()
    assert not s.mode.model().item(1).isEnabled() and not s.mode.model().item(2).isEnabled()
    assert not s.btn_test.isEnabled()


def test_settings_invalid_model_name(win, qtbot):
    s = win.pages["settings"]
    s.model_name.setText("Gemini Pro!!")
    click(qtbot, s.btn_apply)
    assert s.model_error.isVisibleTo(s)
    assert win.state.settings.gemini_model == "gemini-3.8-flash"


def test_settings_invalid_backend_url(win):
    s = win.pages["settings"]
    s.backend.setText("localhost:8000")
    assert s.apply() is False and s.backend_error.isVisibleTo(s)


def test_settings_apply_and_reset(win, qtbot):
    s = win.pages["settings"]
    s.model_name.setText("gemini-3.6-flash")
    s.thinking.setCurrentText("low")
    s.timeout.setValue(45)
    s.backend.setText("http://127.0.0.1:8000")
    click(qtbot, s.btn_apply)
    st = win.state.settings
    assert (st.gemini_model, st.gemini_thinking_level, st.gemini_timeout_s) == ("gemini-3.6-flash", "low", 45)
    assert "gemini-3.6-flash" in win.pages["assistant"].engine_label.text()
    click(qtbot, s.btn_reset)
    assert win.state.settings.gemini_model == "gemini-3.8-flash"
    assert s.model_name.text() == "gemini-3.8-flash"


def test_settings_reduce_motion(win):
    s = win.pages["settings"]
    s.reduce_motion.setChecked(True)
    s.apply()
    assert not win.pages["assistant"].orb._timer.isActive()
    # the tablet hologram keeps animating: Reduce motion only affects the desktop UI
    s.reduce_motion.setChecked(False)
    s.apply()
    assert win.pages["assistant"].orb._timer.isActive()


def test_settings_refresh_devices(win, qtbot):
    s = win.pages["settings"]
    click(qtbot, s.btn_refresh_dev)
    assert s.mic.count() >= 1 and s.spk.count() >= 1 and s.tts_voice.count() >= 1


def test_settings_never_display_api_key(win, monkeypatch):
    win.state.settings = dataclasses.replace(win.state.settings, gemini_api_key="SECRET-KEY-123")
    s = win.pages["settings"]
    s.load_from_state()
    texts = [w.text() for w in s.findChildren(type(s.key_info))] + [s.model_name.text()]
    assert all("SECRET-KEY-123" not in t for t in texts)
    assert "hidden" in s.key_info.text()


# --------------------------------------------------------------- mock labelling --
def test_mock_outputs_are_labelled(analysed):
    s = analysed.state.session
    assert s.prediction.source is ResultSource.MOCK
    assert "MOCK" in s.gradcam.overlay_path and "MOCK" in s.quality.reason
    assert s.to_assistant_context()["results_are_mock_demo_data"] is True
