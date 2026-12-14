"""Avatar integration tests: original files untouched, model served, speech routing, PC + Studio UI."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from hologram import protocol
from hologram.calibration import CalibrationStore
from hologram.display_server import AVATAR_PATH, AVATAR_SHA256, HologramServer, avatar_file_info

ROOT = Path(__file__).resolve().parent.parent
AVATAR_JS = ROOT / "hologram" / "web" / "avatar"
ORIGINAL_SHA256 = {   # files of the NLP project (Age & Emotion Detector), measured on 2026-12-05
    "idleMotion.js": "c1be38b6b4c6f0da63b24de8bf23bca106ded42696d1124284f848c0f4821ccb",
    "faceRig.js": "f0be02ce8050785295c3ad6efcc6b469aa38aff8b49684a56a4c079b46d64f17",
    "morphMap.js": "ed20404220fab74871aa5d42750cf3d6dccbb2f48b3dee8527b9624d986d173a",
    "poseRig.js": "6437e3a2879f88ba6f75309f727c6c9823d6c390f25f16141c57d7f8764de4d9",
    "lipsync.js": "cde944f12dd304773120e939285591503e18a79b611d4a6824939ad67cb3d0b3",
    "speechPlayer.js": "25a22208780015aecdf6b58d6fed599cf5f2d23ede12d693e10c6153cb8af23d",
    "emotionMapping.js": "416b060d8cbfeebe6ea2142bcab3bacbd3509f36fb917cf4fbf659119b41f626",
}
needs_model = pytest.mark.skipif(not AVATAR_PATH.exists(), reason="avatar.glb not copied (see assets/avatar/README.md)")


# ======================================================== original files ==
@pytest.mark.parametrize("name", [n for n in ORIGINAL_SHA256 if n != "speechPlayer.js"])
def test_copied_nlp_modules_are_byte_identical(name):
    assert hashlib.sha256((AVATAR_JS / name).read_bytes()).hexdigest() == ORIGINAL_SHA256[name]


def test_speech_player_only_compat_line_changed():
    text = (AVATAR_JS / "speechPlayer.js").read_text(encoding="utf-8")
    assert text.count("import.meta.env?.DEV") == 1
    restored = text.replace("import.meta.env?.DEV", "import.meta.env.DEV")
    assert hashlib.sha256(restored.encode("utf-8")).hexdigest() == ORIGINAL_SHA256["speechPlayer.js"]


@needs_model
def test_model_is_the_original_file():
    info = avatar_file_info()
    assert info["matches_original"] and info["sha256"] == AVATAR_SHA256 and info["bytes"] == 15375916


def test_model_not_committed_to_git():
    assert "assets/avatar/*.glb" in (ROOT / ".gitignore").read_text()


def test_missing_model_reported(tmp_path):
    info = avatar_file_info(tmp_path / "nope.glb")
    assert info["exists"] is False and info["matches_original"] is False


def test_procedural_fallback_not_used():
    src = (ROOT / "hologram" / "web" / "scene_assistant.js").read_text()
    assert "Procedural" not in src and "AVATAR NOT LOADED" in src


# ================================================================ server ==
@pytest.fixture
def server(qapp):
    srv = HologramServer("tok-avatar-123")
    assert srv.start("127.0.0.1", 0, 0)
    yield srv
    srv.stop()


def _get(srv, path, headers=None):
    out = {}

    def go():
        req = urllib.request.Request(f"http://127.0.0.1:{srv.http_port}{path}", headers=headers or {})
        try:
            r = urllib.request.urlopen(req, timeout=10)
            out.update(code=r.status, body=r.read(), headers=dict(r.headers))
        except urllib.error.HTTPError as e:
            out.update(code=e.code, headers=dict(e.headers))
    t = threading.Thread(target=go)
    t.start()
    t.join(15)
    return out


@needs_model
def test_model_route_with_cache(server):
    r = _get(server, "/models/avatar.glb")
    assert r["code"] == 200 and r["headers"]["Content-Type"] == "model/gltf-binary"
    assert len(r["body"]) == 15375916 and r["body"][:4] == b"glTF"
    etag = r["headers"]["ETag"]
    assert AVATAR_SHA256 in etag and "max-age" in r["headers"]["Cache-Control"]
    assert _get(server, "/models/avatar.glb", {"If-None-Match": etag})["code"] == 304   # tablet re-uses its copy


@pytest.mark.parametrize("path", ["/static/avatar/glbAvatar.js", "/static/avatar/idleMotion.js",
                                  "/static/vendor/addons/loaders/GLTFLoader.js",
                                  "/static/vendor/addons/utils/SkeletonUtils.js",
                                  "/static/vendor/addons/environments/RoomEnvironment.js"])
def test_avatar_modules_served(server, path):
    assert _get(server, path)["code"] == 200


@pytest.mark.parametrize("path", ["/static/avatar/ORIGIN.md", "/static/avatar/../display_server.py",
                                  "/static/avatar/.x.js", "/static/avatar//idleMotion.js", "/models/other.glb"])
def test_avatar_paths_still_locked_down(server, path):
    assert _get(server, path)["code"] == 404


def test_display_page_has_import_map(server):
    body = _get(server, "/display")["body"].decode()
    assert '"three": "/static/three.module.js"' in body and '"three/addons/"' in body


# ============================================================== protocol ==
def test_speak_message_and_language():
    m = json.loads(protocol.encode("speak", id="a", text="hi", lang="en", rate=1, volume=0.5, audible="display"))
    assert m["type"] == "speak" and m["audible"] == "display"
    assert protocol.detect_lang("مرحبا بك") == "ar" and protocol.detect_lang("Hello") == "en"
    assert protocol.detect_lang("Result: النتيجة") == "ar"


@pytest.mark.parametrize("raw", [{"v": 1, "type": "speech_event", "id": "x", "event": "explode"},
                                 {"v": 1, "type": "speech_event", "event": "end"}])
def test_speech_event_validation(raw):
    with pytest.raises(protocol.ProtocolError):
        protocol.decode_client(json.dumps(raw))


def test_assistant_role_allowed():
    protocol.decode_client(json.dumps({"v": 1, "type": "hello", "token": "t", "role": "assistant"}))


# ================================================================== link ==
@pytest.fixture
def link(qapp, tmp_path):
    from config.settings import load_settings
    from core.app_state import AppState
    from hologram.link import HologramLink
    from integration.mock_service import MockAnalysisService
    s = load_settings()
    c = s.load_model_contract()
    lk = HologramLink(AppState(s, c, MockAnalysisService(c, 0.0)), CalibrationStore(tmp_path / "cal.json"),
                      pairing_path=tmp_path / "pair.json", http_port=0, ws_port=0)
    assert lk.start(lan=False)
    yield lk
    lk.stop()


def _pump(qapp, sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


def _client(qapp, srv, role):
    from PySide6.QtCore import QUrl
    from PySide6.QtWebSockets import QWebSocket
    ws = QWebSocket()
    got = []
    ws.textMessageReceived.connect(lambda t: got.append(json.loads(t)))
    ws.connected.connect(lambda: ws.sendTextMessage(json.dumps(
        {"v": 1, "type": "hello", "token": srv.token, "role": role, "screen": {}})))
    ws.open(QUrl(f"ws://127.0.0.1:{srv.ws_port}/"))
    _pump(qapp, 0.5)
    return ws, got


def test_speak_without_tablet_is_silent_everywhere(link):
    sid, audible = link.speak("Hello there")
    assert audible == "none" and link.current_speech["id"] == sid


def test_speak_with_tablet_routes_sound_to_tablet(qapp, link):
    tab, got_tab = _client(qapp, link.server, "display")
    pc, got_pc = _client(qapp, link.server, "assistant")
    sid, audible = link.speak("مرحبا")
    _pump(qapp, 0.3)
    m_tab = [m for m in got_tab if m["type"] == "speak"][-1]
    m_pc = [m for m in got_pc if m["type"] == "speak"][-1]
    assert audible == "display" and m_tab["audible"] == "display" == m_pc["audible"]
    assert m_tab["lang"] == "ar" and m_tab["volume"] == link.voice["volume"]
    tab.close()
    pc.close()


def test_speech_end_only_trusted_from_the_audible_tablet(qapp, link):
    events = []
    link.speech_event.connect(lambda i, e, d: events.append((i, e)))
    tab, _ = _client(qapp, link.server, "display")
    pc, _ = _client(qapp, link.server, "assistant")
    sid, _ = link.speak("Hello")
    pc.sendTextMessage(json.dumps({"v": 1, "type": "speech_event", "id": sid, "event": "end"}))
    _pump(qapp, 0.3)
    assert events == []                                    # the silent PC avatar does not end the speech
    tab.sendTextMessage(json.dumps({"v": 1, "type": "speech_event", "id": sid, "event": "end"}))
    _pump(qapp, 0.3)
    assert events == [(sid, "end")] and link.current_speech is None
    tab.close()
    pc.close()


def test_voice_settings_clamped_persisted_broadcast(qapp, link, tmp_path):
    tab, got = _client(qapp, link.server, "display")
    link.set_voice(volume=1.7, rate=0.1)
    _pump(qapp, 0.3)
    assert link.voice == {"volume": 1.0, "rate": 0.6}
    assert json.loads((tmp_path / "hologram_voice.json").read_text()) == {"volume": 1.0, "rate": 0.6}
    assert got[-1]["type"] == "voice" and got[-1]["volume"] == 1.0
    tab.close()


def test_avatar_status_stored_per_role(qapp, link):
    tab, _ = _client(qapp, link.server, "display")
    tab.sendTextMessage(json.dumps({"v": 1, "type": "avatar_status", "status": "ready", "fps": 31}))
    _pump(qapp, 0.3)
    assert link.avatar_status["display"]["fps"] == 31
    tab.close()


def test_stop_speech_broadcast(qapp, link):
    tab, got = _client(qapp, link.server, "display")
    link.speak("Hello")
    link.stop_speech()
    _pump(qapp, 0.3)
    assert got[-1]["type"] == "stop_speech" and link.current_speech is None
    tab.close()


# ===================================================================== GUI ==
@pytest.fixture
def win(qtbot, qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("SMART_EYE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("HOLOGRAM_HTTP_PORT", "0")
    monkeypatch.setenv("HOLOGRAM_WS_PORT", "0")
    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)
    from main import create_window, dispose_window
    w = create_window(qapp)
    w.state.service.delay_s = 0.05
    w.resize(1440, 900)
    w.show()
    qtbot.waitExposed(w)
    yield w
    dispose_window(w)


def test_pc_assistant_page_shows_the_avatar(win, qtbot):
    from gui import webengine
    a = win.pages["assistant"]
    if not webengine.available():
        assert a.avatar_view is None and a.orb.isVisibleTo(a)
        return
    assert a.avatar_view is not None and not a.orb.isVisibleTo(a)
    qtbot.waitUntil(lambda: "view=avatar" in a.avatar_view.url().toString(), timeout=5000)


def test_assistant_reply_is_spoken_through_the_link(win, qtbot, monkeypatch):
    a = win.pages["assistant"]
    spoken = []
    monkeypatch.setattr(a.link, "speak", lambda text, lang=None: (spoken.append(text), ("id1", "none"))[1])
    a.send("What is a score?")
    qtbot.waitUntil(lambda: bool(spoken), timeout=5000)
    assert not spoken[0].startswith("[Demo reply")                 # the label is not read aloud
    qtbot.waitUntil(lambda: win.state.assistant_state.value == "idle", timeout=10000)


def test_tablet_speech_controls_speaking_state(win, qtbot, monkeypatch):
    from core.app_state import AssistantState
    a = win.pages["assistant"]
    monkeypatch.setattr(a.link, "speak", lambda text, lang=None: ("sid-7", "display"))
    a.send("Explain Grad-CAM")
    qtbot.waitUntil(lambda: a._waiting_speech == "sid-7", timeout=5000)
    qtbot.wait(2500)                                                # text reveal finished, voice still playing
    assert win.state.assistant_state is AssistantState.SPEAKING
    a._on_speech_event("sid-7", "end", "")
    assert win.state.assistant_state is AssistantState.IDLE


def test_tablet_speech_error_shows_error_state(win, qtbot, monkeypatch):
    from core.app_state import AssistantState
    a = win.pages["assistant"]
    monkeypatch.setattr(a.link, "speak", lambda text, lang=None: ("sid-8", "display"))
    a.send("hello")
    qtbot.waitUntil(lambda: a._waiting_speech == "sid-8", timeout=5000)
    a._on_speech_event("sid-8", "error", "synthesis-failed")
    assert win.state.assistant_state is AssistantState.ERROR
    qtbot.waitUntil(lambda: win.state.assistant_state is AssistantState.IDLE, timeout=4000)


def test_stop_button_stops_tablet_speech(win, qtbot, monkeypatch):
    a = win.pages["assistant"]
    stopped = []
    monkeypatch.setattr(a.link, "speak", lambda text, lang=None: ("sid-9", "display"))
    monkeypatch.setattr(a.link, "stop_speech", lambda: stopped.append(True))
    a.send("hello")
    qtbot.waitUntil(lambda: a._waiting_speech == "sid-9", timeout=5000)
    a.stop_speaking()
    assert stopped and win.state.assistant_state.value == "idle"


def test_studio_volume_rate_and_test_buttons(win, qtbot):
    h = win.pages["hologram"]
    h.volume.setValue(40)
    h.rate.setValue(110)
    assert h.link.voice == {"volume": 0.4, "rate": 1.1}
    h.btn_say_ar.click()
    assert any("No tablet" in m for _, m in win.toasts.history)


@needs_model
def test_studio_shows_original_file_ok(win):
    assert "Original file" in win.pages["hologram"].avatar_pill.text()


# ========================================================= real-browser E2E ==
@needs_model
def test_avatar_end_to_end_emulated_tab_a7(qapp):
    pytest.importorskip("playwright")
    from tools.avatar_e2e import run
    try:
        res = run(None)
    except Exception as exc:
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Playwright Chromium not installed")
        raise
    failed = [k for k, v in res["checks"].items() if not v]
    assert not failed, failed
