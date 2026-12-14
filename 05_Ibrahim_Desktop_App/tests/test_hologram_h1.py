"""H1 tests: box geometry, calibration maths, protocol, server, pairing, USB, link."""

from __future__ import annotations

import json
import os
import stat
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWebSockets import QWebSocket

from hologram import box_geometry as geo
from hologram import protocol
from hologram.calibration import Calibration, CalibrationStore
from hologram.display_server import HologramServer
from hologram.network import LanAddress, display_url, qr_image
from hologram.usb_link import parse_devices, setup_reverse


# =============================================================== geometry ==
def test_acrylic_is_exactly_45_degrees():
    assert geo.mirror_slope_deg() == pytest.approx(45.0)


def test_hologram_plane_is_40mm_from_back():
    assert geo.virtual_image_distance_from_back() == pytest.approx(40.0)


def test_screen_size_matches_drawing():
    w, h = geo.SCREEN_MM
    assert w == pytest.approx(226.8, abs=0.05) and h == pytest.approx(136.1, abs=0.05)
    assert w < geo.WINDOW_WIDTH_MM and h < geo.WINDOW_DEPTH_MM   # whole screen visible through the window


def test_back_edge_is_image_top_front_edge_is_bottom():
    top, bottom = geo.row_to_image_height(0), geo.row_to_image_height(geo.SCREEN_PX[1])
    assert top == pytest.approx(141.0, abs=0.1)
    assert bottom == pytest.approx(5.0, abs=0.1)
    assert top > bottom


def test_row_height_roundtrip():
    for h in (12.0, 73.0, 120.0):
        assert geo.row_to_image_height(geo.image_height_to_row(h)) == pytest.approx(h)
    assert geo.image_height_to_row(12.0) == pytest.approx(1138, abs=1)   # example in the plan


def test_double_image_offset():
    assert geo.double_image_offset_mm() == pytest.approx(1.52, abs=0.02)
    assert geo.mm_to_px(geo.double_image_offset_mm()) == pytest.approx(13.4, abs=0.3)


# ============================================================ calibration ==
def test_default_calibration_mirrors_left_right():
    c = Calibration()
    assert (c.rotation, c.flip_h, c.flip_v) == (0, True, False)
    # viewer's left edge (x=0) must be drawn at the tablet's right edge
    assert c.map_point(0, 600) == pytest.approx((2000, 600))
    assert c.map_point(1000, 0) == pytest.approx((1000, 0))      # top stays top


def test_preset_top_toward_front_flips_vertically():
    c = Calibration.top_toward_front()
    assert c.map_point(1000, 0) == pytest.approx((1000, 1200))    # image top -> other tablet edge
    assert c.map_point(0, 600) == pytest.approx((0, 600))         # 180° + mirror = vertical flip


def test_scale_and_offset():
    c = Calibration(flip_h=False, scale=0.5, offset_x_mm=10)
    x, y = c.map_point(0, 0)
    assert x == pytest.approx(500 + 10 * 2000 / 226.8) and y == pytest.approx(300)


@pytest.mark.parametrize("raw,field,expected", [
    ({"scale": 9}, "scale", 1.5), ({"scale": -1}, "scale", 0.5), ({"scale": "x"}, "scale", 1.0),
    ({"scale": float("nan")}, "scale", 1.0), ({"rotation": 95}, "rotation", 90), ({"rotation": 359}, "rotation", 0),
    ({"offset_x_mm": 500}, "offset_x_mm", 40.0), ({"brightness": 0}, "brightness", 0.2),
    ({"flip_v": 1}, "flip_v", True),
])
def test_calibration_input_is_clamped(raw, field, expected):
    assert getattr(Calibration.from_dict(raw), field) == expected


def test_calibration_ignores_unknown_keys():
    assert Calibration.from_dict({"evil": "x", "scale": 1.2}).scale == 1.2


def test_calibration_store_roundtrip_and_corrupt(tmp_path):
    store = CalibrationStore(tmp_path / "cal.json")
    assert store.load() == Calibration()
    c = Calibration(rotation=180, scale=1.1, offset_y_mm=-3)
    store.save(c)
    assert store.load() == c
    (tmp_path / "cal.json").write_text("{broken")
    assert store.load() == Calibration()


# =============================================================== protocol ==
def test_encode_has_version_and_rejects_unknown():
    m = json.loads(protocol.encode("state", scene="retina"))
    assert m["v"] == 1 and m["type"] == "state"
    with pytest.raises(protocol.ProtocolError):
        protocol.encode("format_disk")


@pytest.mark.parametrize("raw", [
    "not json", "[]", json.dumps({"v": 2, "type": "pong"}), json.dumps({"v": 1, "type": "shell"}),
    json.dumps({"v": 1, "type": "hello"}), json.dumps({"v": 1, "type": "hello", "token": "x", "role": "admin"}),
    json.dumps({"v": 1, "type": "calibration_update", "calibration": 5}), "x" * 70000,
])
def test_decode_rejects_bad_messages(raw):
    with pytest.raises(protocol.ProtocolError):
        protocol.decode_client(raw)


def test_data_payload_uses_exact_scores():
    from config.settings import load_settings
    from integration.schemas import AnalysisSession, PredictionResult, ResultSource
    contract = load_settings().load_model_contract()
    s = AnalysisSession()
    scores = [0.123456789, 0.9, 0.0, 1.0, 0.5, 0.33, 0.01, 0.75][:len(contract["output"]["label_order"])]
    s.prediction = PredictionResult.from_scores(scores, contract, ResultSource.MOCK)
    p = protocol.data_payload(s)
    assert [x["score"] for x in p["scores"]] == scores and p["is_mock"] is True
    assert protocol.data_payload(None)["scores"] is None


# ================================================================ network ==
def test_display_url_and_qr():
    url = display_url("192.168.137.1", 8765, "abc12345")
    assert url == "http://192.168.137.1:8765/display?t=abc12345"
    img = qr_image(url)
    assert not img.isNull() and img.width() == img.height() > 100


def test_hotspot_address_label():
    a = LanAddress("192.168.137.1", "Local Area Connection* 10")
    assert a.is_hotspot and "hotspot" in a.label


# ================================================================== server ==
def _pump(qapp, sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


@pytest.fixture
def server(qapp):
    srv = HologramServer("secret-token-123")
    assert srv.start("127.0.0.1", 0, 0)
    yield srv
    srv.stop()


def _http(srv, path):
    out = {}

    def go():
        try:
            r = urllib.request.urlopen(f"http://127.0.0.1:{srv.http_port}{path}", timeout=3)
            out["code"], out["body"], out["type"] = r.status, r.read(), r.headers.get("Content-Type")
        except urllib.error.HTTPError as e:
            out["code"] = e.code
    t = threading.Thread(target=go)
    t.start()
    t.join(5)
    return out


def test_http_routes(server):
    h = _http(server, "/health")
    assert h["code"] == 200 and json.loads(h["body"])["ws_port"] == server.ws_port
    d = _http(server, "/display")
    assert d["code"] == 200 and b"display.js" in d["body"]
    assert _http(server, "/static/display.js")["type"].startswith("text/javascript")
    assert _http(server, "/static/three.module.js")["code"] == 200
    assert _http(server, "/static/manifest.webmanifest")["type"] == "application/manifest+json"


@pytest.mark.parametrize("path", ["/static/../link.py", "/static/..%2Flink.py", "/static/", "/static/.hidden",
                                  "/static/display_server.py", "/etc/passwd", "/static/sub/x.js"])
def test_http_blocks_anything_outside_web_dir(server, path):
    assert _http(server, path)["code"] == 404


def _client(qapp, srv, first=None):
    ws = QWebSocket()
    got, state = [], {"closed": False, "code": None}
    ws.textMessageReceived.connect(lambda t: got.append(json.loads(t)))
    ws.disconnected.connect(lambda: state.update(closed=True, code=ws.closeCode()))
    if first is not None:
        ws.connected.connect(lambda: ws.sendTextMessage(first))
    ws.open(QUrl(f"ws://127.0.0.1:{srv.ws_port}/"))
    _pump(qapp, 0.6)
    return ws, got, state


def _hello(token, role="display"):
    return json.dumps({"v": 1, "type": "hello", "token": token, "role": role,
                       "screen": {"w": 1333, "h": 800, "dpr": 1.5}, "ua": "test"})


def test_ws_pairing_with_valid_token(qapp, server):
    server.set_snapshot([protocol.encode("state", scene="results")])
    joined = []
    server.client_joined.connect(joined.append)
    ws, got, st = _client(qapp, server, _hello("secret-token-123"))
    assert [m["type"] for m in got[:2]] == ["welcome", "state"]
    assert len(server.displays()) == 1 and joined[0]["screen"]["dpr"] == 1.5
    ws.close()


def test_ws_rejects_wrong_token(qapp, server):
    ws, got, st = _client(qapp, server, _hello("WRONG"))
    assert st["closed"] and not got and not server.displays()


def test_ws_rejects_garbage_before_hello(qapp, server):
    ws, got, st = _client(qapp, server, "garbage")
    assert st["closed"] and not server.displays()


def test_ws_disconnects_silent_client(qapp, server, monkeypatch):
    monkeypatch.setattr("hologram.display_server.HELLO_TIMEOUT_MS", 300)
    ws, got, st = _client(qapp, server, None)
    _pump(qapp, 0.6)
    assert st["closed"]


def test_ws_broadcast_ping_pong_status(qapp, server):
    ws, got, st = _client(qapp, server, _hello("secret-token-123"))
    assert server.broadcast(protocol.encode("identify")) == 1
    _pump(qapp, 0.2)
    assert got[-1]["type"] == "identify"
    ws.sendTextMessage(json.dumps({"v": 1, "type": "pong", "t": time.monotonic() * 1000 - 12}))
    ws.sendTextMessage(json.dumps({"v": 1, "type": "status", "fullscreen": True, "fps": 59, "scene": "retina"}))
    _pump(qapp, 0.3)
    c = server.displays()[0]
    assert c.rtt_ms is not None and c.rtt_ms >= 12 and c.status["fps"] == 59
    ws.close()


def test_ws_preview_role_not_counted_as_tablet(qapp, server):
    ws, got, st = _client(qapp, server, _hello("secret-token-123", role="preview"))
    assert got and not server.displays()
    ws.close()


def test_server_stop_and_restart_same_ports(qapp, server):
    hp, wp = server.http_port, server.ws_port
    server.stop()
    assert not server.running
    assert server.start("127.0.0.1", hp, wp)
    assert (server.http_port, server.ws_port) == (hp, wp)


# ==================================================================== link ==
@pytest.fixture
def link(qapp, tmp_path):
    from config.settings import load_settings
    from core.app_state import AppState
    from hologram.link import HologramLink
    from integration.mock_service import MockAnalysisService
    s = load_settings()
    c = s.load_model_contract()
    st = AppState(s, c, MockAnalysisService(c, 0.0))
    lk = HologramLink(st, CalibrationStore(tmp_path / "cal.json"), pairing_path=tmp_path / "pair.json",
                      http_port=0, ws_port=0)
    assert lk.start(lan=False)
    yield lk
    lk.stop()


def test_link_pushes_snapshot_to_new_display(qapp, link):
    link.adjust_calibration(scale=1.2)
    link.set_scene_mode("assistant")
    ws, got, _ = _client(qapp, link.server, _hello(link.token))
    types = [m["type"] for m in got]
    assert types[:5] == ["welcome", "calibration", "voice", "data", "state"]
    assert got[1]["scale"] == 1.2 and got[2]["volume"] == 0.9 and got[4]["scene"] == "assistant"
    ws.close()


def test_link_tablet_calibration_is_validated_saved_broadcast(qapp, link):
    ws, got, _ = _client(qapp, link.server, _hello(link.token))
    ws.sendTextMessage(json.dumps({"v": 1, "type": "calibration_update", "calibration": {"scale": 1.3, "rotation": 91}}))
    _pump(qapp, 0.3)
    assert link.calibration.scale == 1.3 and link.calibration.rotation == 90
    assert link.store.load().scale == 1.3
    assert got[-1]["type"] == "calibration" and got[-1]["rotation"] == 90
    ws.sendTextMessage(json.dumps({"v": 1, "type": "exit_calibration"}))
    link.set_calibrating(True)
    ws.sendTextMessage(json.dumps({"v": 1, "type": "exit_calibration"}))
    _pump(qapp, 0.3)
    assert link.calibrating is False
    ws.close()


def test_link_blackout_priority(link):
    link.set_scene_mode("results")
    link.set_calibrating(True)
    assert link.effective_scene == "calibration"
    link.set_blackout(True)
    assert link.effective_scene == "blackout"
    link.set_blackout(False)
    link.set_calibrating(False)
    assert link.effective_scene == "results"
    with pytest.raises(ValueError):
        link.set_scene_mode("calibration")


def test_pairing_token_persisted_and_regenerated(link, tmp_path):
    from hologram.link import load_or_create_token
    assert load_or_create_token(tmp_path / "pair.json") == link.token
    old = link.token
    assert link.regenerate_token() != old
    assert json.loads((tmp_path / "pair.json").read_text())["token"] == link.token


def test_link_lan_mode_binds_all_interfaces(link):
    assert link.start(lan=True)
    assert link.server.host == "0.0.0.0" and link.mode == "lan"
    for _label, url in link.tablet_urls():
        assert url.endswith(f"/display?t={link.token}")
    assert link.usb_url().startswith("http://localhost:")


# ===================================================================== usb ==
def test_parse_adb_devices():
    out = "List of devices attached\nR52R80ABCDE\tdevice\nemulator-5554\tunauthorized\n\n"
    assert parse_devices(out) == [("R52R80ABCDE", "device"), ("emulator-5554", "unauthorized")]


def _fake_adb(tmp_path, devices: str, reverse_ok: bool = True) -> str:
    """A stand-in adb executable so the USB flow is tested without a tablet."""
    state = tmp_path / "rev.txt"
    script = tmp_path / ("adb.cmd" if os.name == "nt" else "adb")
    py = sys.executable
    body = f'''
import sys, pathlib
a = sys.argv[1:]
st = pathlib.Path(r"{state}")
if a == ["devices"]:
    print("List of devices attached"); print({devices!r}, end="")
elif "reverse" in a and "--list" in a:
    print(st.read_text() if st.exists() else "")
elif "reverse" in a:
    if not {reverse_ok}: sys.stderr.write("error: closed"); sys.exit(1)
    st.write_text((st.read_text() if st.exists() else "") + "UsbFfs tcp:%s tcp:%s\\n" % (a[-2][4:], a[-1][4:]))
'''
    (tmp_path / "fake_adb.py").write_text(body)
    if os.name == "nt":
        script.write_text(f'@"{py}" "{tmp_path / "fake_adb.py"}" %*\n')
    else:
        script.write_text(f'#!/bin/sh\nexec "{py}" "{tmp_path / "fake_adb.py"}" "$@"\n')
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_usb_no_adb(monkeypatch):
    monkeypatch.setattr("hologram.usb_link.find_adb", lambda: None)
    r = setup_reverse([8765, 8766])
    assert not r.ok and "adb not found" in r.message


def test_usb_no_device(tmp_path):
    r = setup_reverse([8765, 8766], adb=_fake_adb(tmp_path, ""))
    assert not r.ok and "No tablet detected" in r.message


def test_usb_unauthorized(tmp_path):
    r = setup_reverse([8765, 8766], adb=_fake_adb(tmp_path, "R52R80ABCDE\tunauthorized\n"))
    assert not r.ok and "Allow" in r.message


def test_usb_reverse_success_is_verified(tmp_path):
    r = setup_reverse([8765, 8766], adb=_fake_adb(tmp_path, "R52R80ABCDE\tdevice\n"))
    assert r.ok, r.steps
    assert any("tcp:8766" in s for s in r.steps)


def test_usb_reverse_failure(tmp_path):
    r = setup_reverse([8765], adb=_fake_adb(tmp_path, "R52R80ABCDE\tdevice\n", reverse_ok=False))
    assert not r.ok and "failed" in r.message


# ========================================================= real-browser E2E ==
def test_end_to_end_with_emulated_tab_a7(qapp, tmp_path):
    pytest.importorskip("playwright")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from tools.hologram_e2e import run
    try:
        res = run(None)
    except Exception as exc:  # browser binary missing etc.
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Playwright Chromium not installed")
        raise
    failed = [k for k, v in res["checks"].items() if not v]
    assert not failed, failed
