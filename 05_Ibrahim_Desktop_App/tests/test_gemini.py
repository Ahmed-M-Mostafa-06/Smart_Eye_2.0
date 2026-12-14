"""Gemini integration: client, error handling, privacy, fallback, Settings test button, Assistant page.

All tests use a fake SDK object (no network, no real key). The optional live test at the end runs
only with SMART_EYE_LIVE_GEMINI=1 and a real GEMINI_API_KEY.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import socket

import httpx2
import pytest
from google.genai import errors

from ai.assistant_engine import SOURCE_DEMO, SOURCE_GEMINI, AssistantEngine, gemini_badge, history_for_gemini
from ai.gemini_client import (
    GeminiClient, GeminiStatus, build_contents, classify, redact, sanitize_context,
)
from config.settings import Settings
from integration.mock_service import DEMO_PREFIX
from integration.schemas import AnalysisSession, ChatTurn

FAKE_KEY = "AIzaSyFAKE-test-key-0123456789abcdefghij"


# ------------------------------------------------------------------ fakes --
class _Resp:
    def __init__(self, text):
        self.text = text


class FakeSDK:
    """Stands in for google.genai.Client: records every call, replays a script of outcomes."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes) or ["OK"]
        self.calls: list[dict] = []
        self.models = self

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        out = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(out, BaseException):
            raise out
        return _Resp(out)


def factory_for(sdk, seen=None):
    def make(api_key, timeout_s):
        if seen is not None:
            seen.append((api_key, timeout_s))
        return sdk
    return make


def settings(**kw):
    base = dict(gemini_api_key=FAKE_KEY, gemini_model="gemini-3.8-flash", gemini_timeout_s=30,
                gemini_max_retries=2, gemini_thinking_level="medium")
    base.update(kw)
    return Settings(**base)


def client(sdk, **kw):
    return GeminiClient(settings(**kw), factory_for(sdk), sleep=lambda _s: None)


def api_error(code, status, message, cls=None):
    cls = cls or (errors.ServerError if code >= 500 else errors.ClientError)
    return cls(code, {"error": {"code": code, "status": status, "message": message}})


INVALID_KEY = api_error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.")
QUOTA = api_error(429, "RESOURCE_EXHAUSTED", "Resource has been exhausted (e.g. check quota).")
SERVER = api_error(503, "UNAVAILABLE", "The model is overloaded. Please try again later.")


def session_with_results() -> AnalysisSession:
    from config.settings import load_settings
    from integration.mock_service import MockAnalysisService, ensure_demo_image

    contract = load_settings().load_model_contract()
    s = AnalysisSession(image_path=str(ensure_demo_image()))
    out = MockAnalysisService(contract, 0.0).analyze(s.image_path, s.session_id, str(os.environ["SMART_EYE_DATA_DIR"]))
    s.quality, s.prediction, s.gradcam = out.quality, out.prediction, out.gradcam
    return s


# ------------------------------------------------------- 1. success --
def test_successful_connection_test_is_a_real_generate_call():
    sdk = FakeSDK("OK")
    seen = []
    r = GeminiClient(settings(), factory_for(sdk, seen)).test_connection()
    assert r.ok and r.status is GeminiStatus.OK and r.text == "OK" and r.attempts == 1
    assert len(sdk.calls) == 1 and sdk.calls[0]["model"] == "gemini-3.8-flash"
    assert seen == [(FAKE_KEY, 30)]  # key handed only to the SDK constructor, timeout from settings


def test_ask_uses_configured_model_and_thinking_level_unchanged():
    sdk = FakeSDK("Sure.")
    r = client(sdk, gemini_model="gemini-3.6-flash", gemini_thinking_level="high").ask("hi", {})
    assert r.ok and r.model == "gemini-3.6-flash"
    call = sdk.calls[0]
    assert call["model"] == "gemini-3.6-flash"  # never silently replaced
    assert str(call["config"].thinking_config.thinking_level).lower().endswith("high")
    assert "not a medical device" in call["config"].system_instruction.lower()
    assert call["config"].temperature is None  # Gemini 3: no temperature / top_p / top_k


# ------------------------------------------- 2. errors (each mapped) --
@pytest.mark.parametrize("exc, status, retried", [
    (INVALID_KEY, GeminiStatus.INVALID_KEY, False),
    (api_error(401, "UNAUTHENTICATED", "Request had invalid authentication credentials."), GeminiStatus.INVALID_KEY,
     False),
    (api_error(403, "PERMISSION_DENIED", "Your API key was reported as leaked."), GeminiStatus.PERMISSION, False),
    (api_error(404, "NOT_FOUND", "models/gemini-9 is not found"), GeminiStatus.MODEL_NOT_FOUND, False),
    (QUOTA, GeminiStatus.QUOTA, True),
    (SERVER, GeminiStatus.OVERLOADED, True),
    (api_error(500, "INTERNAL", "Internal error"), GeminiStatus.SERVER, True),
    (httpx2.ReadTimeout("The read operation timed out"), GeminiStatus.TIMEOUT, True),
    (httpx2.ConnectError("[Errno 11001] getaddrinfo failed"), GeminiStatus.NETWORK, True),
    (socket.gaierror(11001, "getaddrinfo failed"), GeminiStatus.NETWORK, True),
    (TimeoutError("timed out"), GeminiStatus.TIMEOUT, True),
])
def test_errors_are_classified_and_only_transient_ones_retried(exc, status, retried):
    sdk = FakeSDK(exc)
    r = client(sdk, gemini_max_retries=2).ask("q", {})
    assert not r.ok and r.status is status and r.text == ""
    assert len(sdk.calls) == (3 if retried else 1)
    assert r.message and FAKE_KEY not in r.message


def test_invalid_api_key_message():
    r = client(FakeSDK(INVALID_KEY)).test_connection()
    assert r.status is GeminiStatus.INVALID_KEY and r.http_code == 400
    assert "invalid key" in r.message.lower() and ".env" in r.message


def test_model_not_found_message_does_not_change_model():
    r = client(FakeSDK(api_error(404, "NOT_FOUND", "not found")), gemini_model="gemini-3.8-flashh").test_connection()
    assert r.status is GeminiStatus.MODEL_NOT_FOUND and "gemini-3.8-flashh" in r.message
    assert "does not change it" in r.message


def test_timeout_message_uses_configured_timeout():
    r = client(FakeSDK(httpx2.ReadTimeout("timed out")), gemini_timeout_s=12, gemini_max_retries=0).ask("q", {})
    assert r.status is GeminiStatus.TIMEOUT and "12 s" in r.message and r.attempts == 1


def test_quota_then_success_recovers_with_backoff():
    sleeps = []
    sdk = FakeSDK(QUOTA, "Answer after retry")
    r = GeminiClient(settings(gemini_max_retries=3), factory_for(sdk), sleep=sleeps.append).ask("q", {})
    assert r.ok and r.attempts == 2 and r.text == "Answer after retry"
    assert len(sleeps) == 1 and 0.8 <= sleeps[0] <= 1.3


def test_empty_answer_is_not_success():
    r = client(FakeSDK("   ")).ask("q", {})
    assert not r.ok and r.status is GeminiStatus.EMPTY


def test_no_key_never_calls_google():
    sdk = FakeSDK("OK")
    r = client(sdk, gemini_api_key="").test_connection()
    assert r.status is GeminiStatus.NOT_CONFIGURED and sdk.calls == []


def test_client_setup_failure_is_reported_not_raised():
    def boom(_k, _t):
        raise ValueError(f"bad key {FAKE_KEY}")
    r = GeminiClient(settings(), boom).test_connection()
    assert not r.ok and FAKE_KEY not in r.message


# ---------------------------------------------- 3. secrets & privacy --
def test_key_never_in_logs_or_messages(caplog):
    leaky = api_error(400, "INVALID_ARGUMENT", f"API key not valid: key={FAKE_KEY}")
    with caplog.at_level(logging.DEBUG):
        r = client(FakeSDK(leaky)).ask("q", {})
    assert FAKE_KEY not in caplog.text and FAKE_KEY not in r.message and FAKE_KEY not in repr(r)
    assert FAKE_KEY not in repr(settings())  # Settings hides the key in repr too


def test_redact_patterns():
    assert FAKE_KEY not in redact(f"url?key={FAKE_KEY}&alt=json")
    assert "AIza" not in redact("leaked AIzaSyD0000000000000000000000000000000 here")
    assert redact("secret-value-x", "secret-value-x") == "[hidden]"


def test_sanitize_drops_paths_bytes_and_secrets():
    ctx = {"session_id": "SE-1", "image_path": "C:\\Users\\GAMING STORE\\eye.png",
           "overlay": "F:\\SMART_EYE_2\\sessions\\x_gradcam.png", "unix": "/home/user/eye.jpg",
           "pixels": b"\x89PNG", "api_key": FAKE_KEY, "token": "abc",
           "model_predictions": [{"label": "Diabetes (D)", "sigmoid_score": 0.71, "threshold": None}]}
    clean = sanitize_context(ctx)
    dumped = json.dumps(clean)
    assert clean["session_id"] == "SE-1" and clean["model_predictions"][0]["sigmoid_score"] == 0.71
    for bad in ("GAMING STORE", "SMART_EYE_2", "/home/user", "PNG", FAKE_KEY, "abc"):
        assert bad not in dumped


def test_request_payload_has_no_image_path_or_key():
    s = session_with_results()
    sdk = FakeSDK("explained")
    client(sdk).ask("What is the highest score?", s.to_assistant_context(), [("user", "hello")])
    payload = json.dumps(sdk.calls[0]["contents"], ensure_ascii=False)
    assert s.image_path and s.image_path not in payload and "demo_fundus" not in payload
    assert s.gradcam.overlay_path not in payload
    assert FAKE_KEY not in payload and FAKE_KEY not in str(sdk.calls[0]["config"])
    top = max(s.prediction.labels, key=lambda lp: lp.score)
    assert str(top.score) in payload  # the model's exact numbers are given to Gemini to explain
    turn = sdk.calls[0]["contents"][-1]["parts"][0]["text"]
    ctx = json.loads(turn.split("SESSION_CONTEXT (JSON):\n", 1)[1].split("\n\nQUESTION:", 1)[0])
    assert ctx["results_are_mock_demo_data"] is True and ctx["session_id"] == s.session_id


def test_history_excludes_demo_replies_and_is_limited():
    conv = [ChatTurn("user", "q1"), ChatTurn("assistant", DEMO_PREFIX + "demo", source="demo"),
            ChatTurn("user", "q2"), ChatTurn("assistant", "real", source="gemini", note="gemini-3.8-flash")]
    assert history_for_gemini(conv) == [("user", "q1"), ("user", "q2"), ("assistant", "real")]
    contents = build_contents("q", {}, [("user", f"m{i}") for i in range(20)])
    assert len(contents) == 7 and contents[-1]["parts"][0]["text"].endswith("q")


# ------------------------------------------------------ 4. fallback --
def test_engine_uses_gemini_when_it_works():
    eng = AssistantEngine(factory_for(FakeSDK("Real Gemini text")))
    r = eng.reply(settings(), "What is the highest score?", {}, [])
    assert r.source == SOURCE_GEMINI and r.text == "Real Gemini text" and r.spoken == r.text
    assert not r.text.startswith(DEMO_PREFIX) and r.note == "gemini-3.8-flash"


@pytest.mark.parametrize("exc, reason", [(INVALID_KEY, "invalid API key"), (QUOTA, "quota / rate limit"),
                                         (httpx2.ConnectError("down"), "no network"),
                                         (httpx2.ReadTimeout("slow"), "timeout")])
def test_engine_falls_back_to_labelled_demo(exc, reason):
    eng = AssistantEngine(factory_for(FakeSDK(exc)))
    eng.client(settings(gemini_max_retries=0))._sleep = lambda _s: None
    r = eng.reply(settings(gemini_max_retries=0), "How do I use the app?", {}, [])
    assert r.source == SOURCE_DEMO and r.text.startswith(DEMO_PREFIX) and not r.spoken.startswith("[")
    assert r.note == reason and not r.gemini.ok


def test_engine_without_key_is_demo_and_offline():
    sdk = FakeSDK("never")
    r = AssistantEngine(factory_for(sdk)).reply(settings(gemini_api_key=""), "hi", {}, [])
    assert r.source == SOURCE_DEMO and sdk.calls == [] and r.gemini.status is GeminiStatus.NOT_CONFIGURED


def test_badge_never_claims_connected_without_success():
    s = settings()
    assert gemini_badge(settings(gemini_api_key=""), None)[0].startswith("Demo replies")
    assert "not verified" in gemini_badge(s, None)[0]
    bad = client(FakeSDK(INVALID_KEY)).test_connection()
    assert "connected" not in gemini_badge(s, bad)[0].lower() and "invalid API key" in gemini_badge(s, bad)[0]
    good = client(FakeSDK("OK")).test_connection()
    assert gemini_badge(s, good) == ("Gemini connected · gemini-3.8-flash", "success")


def test_classify_unknown_error():
    assert classify(RuntimeError("weird"))[0] is GeminiStatus.ERROR


# ------------------------------------------------------------ 5. GUI --
@pytest.fixture
def gwin(qtbot, qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("SMART_EYE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("HOLOGRAM_HTTP_PORT", "0")
    monkeypatch.setenv("HOLOGRAM_WS_PORT", "0")
    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)
    from main import create_window, dispose_window

    w = create_window(qapp)
    w.state.service.delay_s = 0.05
    w.show()
    qtbot.waitExposed(w)
    yield w
    dispose_window(w)


def _with_fake_gemini(win, sdk):
    win.state.assistant_engine = AssistantEngine(factory_for(sdk))
    win.state.update_settings(gemini_api_key=FAKE_KEY, gemini_max_retries=0)
    win.pages["settings"].load_from_state()


def test_settings_test_button_success(gwin, qtbot):
    sdk = FakeSDK("OK")
    _with_fake_gemini(gwin, sdk)
    s = gwin.pages["settings"]
    assert s.btn_test.isEnabled() and "not verified" in s.gem_status.text()
    assert "not verified" in gwin.pages["assistant"].engine_pill.text()
    qtbot.mouseClick(s.btn_test, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: gwin.state.gemini_last is not None, timeout=5000)
    assert len(sdk.calls) == 1
    assert s.gem_status.text().endswith("Connected") and "Real request OK" in s.test_result.text()
    assert gwin.pages["assistant"].engine_pill.text().endswith("Gemini connected · gemini-3.8-flash")
    assert gwin.sidebar.gemini_pill.text().endswith("Gemini: connected")
    assert FAKE_KEY not in s.test_result.text()


def test_settings_test_button_invalid_key(gwin, qtbot):
    _with_fake_gemini(gwin, FakeSDK(INVALID_KEY))
    s = gwin.pages["settings"]
    s.test_connection()
    qtbot.waitUntil(lambda: gwin.state.gemini_last is not None, timeout=5000)
    assert s.gem_status.text().endswith("Connection failed") and "invalid key" in s.test_result.text().lower()
    assert "connected ·" not in gwin.pages["assistant"].engine_pill.text().lower()
    assert s.btn_test.isEnabled()


def test_model_change_resets_verification(gwin, qtbot):
    _with_fake_gemini(gwin, FakeSDK("OK"))
    gwin.pages["settings"].test_connection()
    qtbot.waitUntil(lambda: gwin.state.gemini_last is not None, timeout=5000)
    gwin.state.update_settings(gemini_model="gemini-3.6-flash")
    assert gwin.state.gemini_last is None
    assert "not verified" in gwin.pages["assistant"].engine_pill.text()


def _analyse(win, qtbot):
    from core.app_state import AppPhase
    from integration.mock_service import ensure_demo_image

    win.state.load_image(ensure_demo_image())
    win.state.run_analysis()
    qtbot.waitUntil(lambda: win.state.phase is AppPhase.RESULTS_READY, timeout=8000)


def test_assistant_real_gemini_reply_labelled_and_results_untouched(gwin, qtbot):
    from core.app_state import AssistantState

    _analyse(gwin, qtbot)
    sdk = FakeSDK("The highest score belongs to one label; these are demo numbers.")
    _with_fake_gemini(gwin, sdk)
    before = dataclasses.asdict(gwin.state.session.prediction)
    a = gwin.pages["assistant"]
    seen = []
    gwin.state.assistant_state_changed.connect(seen.append)
    a.send("What is the highest score?")
    qtbot.waitUntil(lambda: gwin.state.assistant_state is AssistantState.IDLE, timeout=10000)
    assert seen == [AssistantState.PROCESSING, AssistantState.SPEAKING, AssistantState.IDLE]
    t = gwin.state.session.conversation[-1]
    assert (t.role, t.source, t.note) == ("assistant", "gemini", "gemini-3.8-flash")
    assert not t.text.startswith(DEMO_PREFIX)
    assert dataclasses.asdict(gwin.state.session.prediction) == before  # Gemini never changes model output
    assert gwin.state.gemini_last.ok
    payload = json.dumps(sdk.calls[0]["contents"])
    assert gwin.state.session.image_path not in payload


def test_assistant_falls_back_to_demo_when_gemini_fails(gwin, qtbot):
    from core.app_state import AssistantState

    _analyse(gwin, qtbot)
    _with_fake_gemini(gwin, FakeSDK(QUOTA))
    toasts = []
    gwin.state.notify.connect(lambda lvl, msg: toasts.append((lvl, msg)))
    gwin.pages["assistant"].send("What is the highest score?")
    qtbot.waitUntil(lambda: gwin.state.assistant_state is AssistantState.IDLE, timeout=10000)
    t = gwin.state.session.conversation[-1]
    assert t.text.startswith(DEMO_PREFIX) and t.source == "demo" and t.note == "quota / rate limit"
    assert any(lvl == "warning" and "Quota" in msg for lvl, msg in toasts)
    assert "unavailable" in gwin.pages["assistant"].engine_pill.text()


def test_assistant_cancel_ignores_late_gemini_answer(gwin, qtbot):
    from core.app_state import AssistantState

    _with_fake_gemini(gwin, FakeSDK("late answer"))
    a = gwin.pages["assistant"]
    a.send("hello")
    a.stop_speaking()
    qtbot.wait(800)
    assert gwin.state.assistant_state is AssistantState.IDLE
    assert all(t.text != "late answer" for t in gwin.state.session.conversation)


# ----------------------------------------------------- 6. live (opt-in) --
@pytest.mark.skipif(os.environ.get("SMART_EYE_LIVE_GEMINI") != "1", reason="set SMART_EYE_LIVE_GEMINI=1 to call Google")
def test_live_gemini_connection():
    from config.settings import load_settings

    s = load_settings()
    assert s.gemini_configured, "GEMINI_API_KEY is not set"
    r = GeminiClient(s).test_connection()
    assert r.ok, f"{r.status.value}: {r.message}"


# ------------------------------- 7. real SDK against a local fake Google server --
class _FakeGoogle:
    """Tiny HTTP server that answers like the Gemini REST API, so the REAL google-genai client,
    its HTTP stack and its exception types are exercised without internet."""

    def __init__(self, mode):
        import http.server
        import threading

        outer = self
        self.mode = mode
        self.requests: list[dict] = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: D401
                pass

            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body.decode()})
                if outer.mode == "hang":
                    import time as _t
                    _t.sleep(5)
                    return
                code, payload = {
                    "ok": (200, {"candidates": [{"content": {"role": "model", "parts": [{"text": "OK"}]},
                                                 "finishReason": "STOP"}]}),
                    "badkey": (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                               "message": "API key not valid. Please pass a valid API key.",
                                               "details": [{"reason": "API_KEY_INVALID"}]}}),
                    "quota": (429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                              "message": "You exceeded your current quota."}}),
                    "down": (503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}}),
                    # exactly what Windows received (smart_eye.log, 2026-12-06 01:58)
                    "deadline": (504, {"error": {"code": 504, "status": "DEADLINE_EXCEEDED",
                                                 "message": "Deadline expired before operation could complete."}}),
                }[outer.mode]
                data = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _real_sdk_factory(base_url):
    def make(api_key, timeout_s):
        from google import genai
        from google.genai import types

        return genai.Client(api_key=api_key, http_options=types.HttpOptions(
            base_url=base_url, timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)))
    return make


@pytest.fixture
def no_proxy(monkeypatch):
    for k in list(os.environ):
        if k.lower().endswith("_proxy"):
            monkeypatch.delenv(k, raising=False)


@pytest.mark.parametrize("mode, status", [("ok", GeminiStatus.OK), ("badkey", GeminiStatus.INVALID_KEY),
                                          ("quota", GeminiStatus.QUOTA), ("down", GeminiStatus.OVERLOADED)])
def test_real_sdk_responses(mode, status, no_proxy):
    srv = _FakeGoogle(mode)
    try:
        c = GeminiClient(settings(gemini_max_retries=1), _real_sdk_factory(srv.url), sleep=lambda _s: None)
        r = c.test_connection()
        assert r.status is status, r.message
        assert len(srv.requests) == (2 if status in (GeminiStatus.QUOTA, GeminiStatus.OVERLOADED) else 1)
        req = srv.requests[0]
        assert "gemini-3.8-flash:generateContent" in req["path"]
        assert FAKE_KEY not in req["path"] and FAKE_KEY not in req["body"]  # key only in the header
        assert req["headers"].get("x-goog-api-key") == FAKE_KEY
    finally:
        srv.close()


def test_real_sdk_timeout(no_proxy):
    srv = _FakeGoogle("hang")
    try:
        r = GeminiClient(settings(gemini_timeout_s=1, gemini_max_retries=0), _real_sdk_factory(srv.url)).ask("q", {})
        assert r.status is GeminiStatus.TIMEOUT and r.latency_ms < 4000
    finally:
        srv.close()


def test_real_sdk_network_failure(no_proxy):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # closed again: nothing listens there
    r = GeminiClient(settings(gemini_max_retries=0), _real_sdk_factory(f"http://127.0.0.1:{port}")).ask("q", {})
    assert r.status is GeminiStatus.NETWORK, r.message


# ------------------ 8. the real Windows failure: 504 DEADLINE_EXCEEDED from Google --
WIN_504 = api_error(504, "DEADLINE_EXCEEDED", "Deadline expired before operation could complete.")
WIN_503 = api_error(503, "UNAVAILABLE", "This model is currently experiencing high demand. Spikes in demand are "
                                        "usually temporary. Please try again later.")


class FakeClock:
    """Each generate_content call 'takes' `per_call` seconds, like the ~28 s 504s on Windows."""

    def __init__(self, per_call=28.0):
        self.t, self.per_call = 1000.0, per_call

    def __call__(self):
        return self.t


class SlowSDK(FakeSDK):
    def __init__(self, clock, *outcomes):
        super().__init__(*outcomes)
        self.clock = clock

    def generate_content(self, **kw):
        self.clock.t += self.clock.per_call
        return super().generate_content(**kw)


def test_google_504_is_a_server_deadline_not_a_network_timeout():
    r = client(FakeSDK(WIN_504), gemini_max_retries=0).test_connection()
    assert r.status is GeminiStatus.SERVER_DEADLINE and r.http_code == 504
    assert "network and API key are fine" in r.message and "504 DEADLINE_EXCEEDED" in r.message
    assert "30 s" in r.message and "client timeout" not in r.message


def test_google_503_high_demand_is_overloaded():
    r = client(FakeSDK(WIN_503), gemini_max_retries=0).ask("q", {})
    assert r.status is GeminiStatus.OVERLOADED and "overloaded" in r.message and "API key are fine" in r.message


def test_windows_sequence_no_longer_retries_for_two_minutes():
    """Windows log: 4 attempts x ~28 s = ~2 minutes before the error appeared. Now: at most 2 calls."""
    clock = FakeClock(28.0)
    sdk = SlowSDK(clock, WIN_504)
    r = GeminiClient(settings(gemini_max_retries=3, gemini_timeout_s=30), factory_for(sdk),
                     sleep=lambda p: setattr(clock, "t", clock.t + p), clock=clock).ask("q", {})
    assert r.status is GeminiStatus.SERVER_DEADLINE
    assert len(sdk.calls) == 2  # one retry for a deadline error, then stop
    assert clock.t - 1000.0 <= 2 * 30 + 2  # total time stays within the 2 x timeout budget


def test_time_budget_limits_retries_for_slow_overload():
    clock = FakeClock(25.0)
    sdk = SlowSDK(clock, WIN_503)
    r = GeminiClient(settings(gemini_max_retries=5, gemini_timeout_s=30), factory_for(sdk),
                     sleep=lambda p: setattr(clock, "t", clock.t + p), clock=clock).ask("q", {})
    assert r.status is GeminiStatus.OVERLOADED and len(sdk.calls) == 2
    assert clock.t - 1000.0 <= 60 + 1


def test_fast_503_still_gets_its_retries():
    clock = FakeClock(0.5)
    sdk = SlowSDK(clock, WIN_503, WIN_503, "answer")
    r = GeminiClient(settings(gemini_max_retries=3), factory_for(sdk),
                     sleep=lambda p: setattr(clock, "t", clock.t + p), clock=clock).ask("q", {})
    assert r.ok and r.attempts == 3


def test_connection_test_retries_at_most_once():
    sdk = FakeSDK(WIN_503)
    client(sdk, gemini_max_retries=3).test_connection()
    assert len(sdk.calls) == 2


def test_automatic_function_calling_disabled():
    sdk = FakeSDK("ok")
    client(sdk).ask("q", {})
    assert sdk.calls[0]["config"].automatic_function_calling.disable is True


def test_engine_note_for_deadline():
    eng = AssistantEngine(factory_for(FakeSDK(WIN_504)))
    r = eng.reply(settings(gemini_max_retries=0), "hi", {}, [])
    assert r.source == SOURCE_DEMO and r.note == "Google deadline exceeded (504)"


def test_real_sdk_sends_the_timeout_as_google_server_deadline(no_proxy):
    """Root-cause mechanism: google-genai forwards the client timeout as X-Server-Timeout, so Google itself
    stops generating at that deadline and answers 504 DEADLINE_EXCEEDED."""
    srv = _FakeGoogle("deadline")
    try:
        r = GeminiClient(settings(gemini_timeout_s=30, gemini_max_retries=0), _real_sdk_factory(srv.url)).ask("q", {})
        assert r.status is GeminiStatus.SERVER_DEADLINE and r.http_code == 504
        assert srv.requests[0]["headers"].get("X-Server-Timeout") == "30"
    finally:
        srv.close()


# ------------------------------------------------- 9. diagnostic script --
def _res(ok, status=GeminiStatus.OK, ms=1000):
    from ai.gemini_client import GeminiResult
    return GeminiResult(ok, status, "OK" if ok else "", "", "gemini-3.8-flash", ms, 1, 200 if ok else 504)


@pytest.mark.parametrize("kw, expect", [
    (dict(dns=False, tcp=False, tls=False, model_get=None, app=None, long=None, compare=None), "DNS"),
    (dict(dns=True, tcp=False, tls=False, model_get=None, app=None, long=None, compare=None), "TCP"),
    (dict(dns=True, tcp=True, tls=False, model_get=None, app=None, long=None, compare=None), "TLS"),
    (dict(dns=True, tcp=True, tls=True, model_get=400, app=None, long=None, compare=None), "API key"),
    (dict(dns=True, tcp=True, tls=True, model_get=404, app=None, long=None, compare=None), "Model"),
    (dict(dns=True, tcp=True, tls=True, model_get=200, app=_res(True), long=None, compare=None), "works now"),
    (dict(dns=True, tcp=True, tls=True, model_get=200, app=_res(False, GeminiStatus.SERVER_DEADLINE),
          long=_res(True, ms=41000), compare=None), "GEMINI_TIMEOUT_SECONDS=62"),
    (dict(dns=True, tcp=True, tls=True, model_get=200, app=_res(False, GeminiStatus.SERVER_DEADLINE),
          long=_res(False, GeminiStatus.SERVER_DEADLINE), compare=_res(True, ms=2100)), "Model capacity"),
    (dict(dns=True, tcp=True, tls=True, model_get=200, app=_res(False, GeminiStatus.OVERLOADED),
          long=_res(False, GeminiStatus.OVERLOADED), compare=_res(False, GeminiStatus.OVERLOADED)), "Google side"),
])
def test_diagnose_verdicts(kw, expect):
    from tools.gemini_diagnose import Report, conclude
    assert expect in conclude(Report(FAKE_KEY), settings(), **kw)


def test_diagnose_report_never_contains_key(tmp_path, monkeypatch, capsys):
    import tools.gemini_diagnose as d

    monkeypatch.setenv("SMART_EYE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(d, "load_settings", lambda: settings())
    monkeypatch.setattr(d, "step_dns", lambda rep: (rep.add(d.Step("DNS lookup", True, 0.01, f"leak {FAKE_KEY}")),
                                                    ["142.250.0.1"])[1])
    monkeypatch.setattr(d, "step_tcp", lambda rep: True)
    monkeypatch.setattr(d, "step_tls", lambda rep: True)
    monkeypatch.setattr(d, "step_model_get", lambda rep, s: 200)
    calls = []

    def fake_generate(rep, s, name, **o):
        calls.append(o)
        return _res(False, GeminiStatus.SERVER_DEADLINE) if len(calls) == 1 else _res(True, ms=40000)
    monkeypatch.setattr(d, "step_generate", fake_generate)
    assert d.main([]) == 1
    out = capsys.readouterr().out
    saved = (tmp_path / "logs" / "gemini_diagnostic.txt").read_text(encoding="utf-8")
    assert FAKE_KEY not in out and FAKE_KEY not in saved and "[hidden]" in saved
    assert "Slow generation" in saved and calls[1]["gemini_timeout_s"] == 120
