"""GEMINI_TIMEOUT_SECONDS=45 (measured on Windows, 2026-12-06) is really used everywhere.

Windows diagnostic: deadline 30 s -> Google 504 after 28.3 s; deadline 120 s -> answer in 7.6 s.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from ai.assistant_engine import AssistantEngine
from ai.gemini_client import GeminiClient, GeminiStatus
from tests.test_gemini import FAKE_KEY, FakeSDK, _FakeGoogle, _real_sdk_factory, _res, factory_for, no_proxy  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def _settings_from_env(monkeypatch, **env):
    from config.settings import load_settings

    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)  # never the real .env here
    for k in ("GEMINI_TIMEOUT_SECONDS", "GEMINI_MAX_RETRIES", "GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return load_settings()


def test_default_timeout_is_45_and_model_unchanged(monkeypatch):
    s = _settings_from_env(monkeypatch)
    assert s.gemini_timeout_s == 45 and s.gemini_model == "gemini-3.8-flash"


def test_env_value_45_is_read(monkeypatch):
    assert _settings_from_env(monkeypatch, GEMINI_TIMEOUT_SECONDS="45").gemini_timeout_s == 45
    assert _settings_from_env(monkeypatch, GEMINI_TIMEOUT_SECONDS="60").gemini_timeout_s == 60  # still configurable


def test_env_example_documents_45():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "GEMINI_TIMEOUT_SECONDS=45" in text and "GEMINI_MODEL=gemini-3.8-flash" in text
    assert "GEMINI_API_KEY=\n" in text  # template never contains a key


@pytest.mark.parametrize("call", ["test_connection", "ask"])
def test_real_sdk_sends_45_s_deadline_to_google(call, monkeypatch, no_proxy):  # noqa: F811
    """Test Connection and real Assistant messages both send X-Server-Timeout: 45."""
    s = _settings_from_env(monkeypatch, GEMINI_MAX_RETRIES="0")
    srv = _FakeGoogle("ok")
    try:
        c = GeminiClient(s, _real_sdk_factory(srv.url))
        r = c.test_connection() if call == "test_connection" else c.ask("What is a sigmoid score?", {})
        assert r.ok
        req = srv.requests[0]
        assert req["headers"].get("X-Server-Timeout") == "45"
        assert "gemini-3.8-flash:generateContent" in req["path"]
    finally:
        srv.close()


def test_default_factory_builds_45_s_http_timeout(monkeypatch):
    from ai import gemini_client

    seen = {}

    class FakeClient:
        def __init__(self, api_key, http_options):
            seen["timeout_ms"] = http_options.timeout
            seen["attempts"] = http_options.retry_options.attempts

    monkeypatch.setattr("google.genai.Client", FakeClient)
    gemini_client._default_factory(FAKE_KEY, 45)
    assert seen == {"timeout_ms": 45000, "attempts": 1}


def test_504_message_names_the_45_s_deadline(monkeypatch):
    from tests.test_gemini import WIN_504

    s = _settings_from_env(monkeypatch, GEMINI_MAX_RETRIES="0")
    r = GeminiClient(s, factory_for(FakeSDK(WIN_504))).test_connection()
    assert r.status is GeminiStatus.SERVER_DEADLINE and "45 s deadline" in r.message


def test_diagnose_verdict_for_the_measured_windows_numbers():
    import dataclasses

    from config.settings import Settings
    from tools.gemini_diagnose import Report, conclude

    s = Settings(gemini_api_key=FAKE_KEY, gemini_timeout_s=30)
    app = dataclasses.replace(_res(False, GeminiStatus.SERVER_DEADLINE), latency_ms=28280)
    v = conclude(Report(FAKE_KEY), s, dns=True, tcp=True, tls=True, model_get=200, app=app,
                 long=_res(True, ms=7620), compare=None)
    assert "Deadline too tight" in v and "7.6 s" in v and "GEMINI_TIMEOUT_SECONDS=45" in v
    assert "more than the" not in v  # 7.6 s is NOT more than 30 s (old wording was wrong)


# ---------------------------------------------------------------- GUI --
@pytest.fixture
def win45(qtbot, qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.delenv("GEMINI_TIMEOUT_SECONDS", raising=False)
    monkeypatch.setenv("SMART_EYE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("HOLOGRAM_HTTP_PORT", "0")
    monkeypatch.setenv("HOLOGRAM_WS_PORT", "0")
    from main import create_window, dispose_window

    w = create_window(qapp)
    w.show()
    qtbot.waitExposed(w)
    yield w
    dispose_window(w)


def test_settings_page_and_both_gui_paths_use_45(win45, qtbot):
    from core.app_state import AssistantState

    seen = []
    win45.state.assistant_engine = AssistantEngine(factory_for(FakeSDK("OK"), seen))
    win45.state.update_settings(gemini_api_key=FAKE_KEY)
    page = win45.pages["settings"]
    page.load_from_state()
    assert win45.state.settings.gemini_timeout_s == 45 and page.timeout.value() == 45
    assert win45.state.settings.gemini_model == "gemini-3.8-flash"

    qtbot.mouseClick(page.btn_test, Qt.MouseButton.LeftButton)           # Test Connection
    qtbot.waitUntil(lambda: win45.state.gemini_last is not None, timeout=5000)
    assert win45.state.gemini_last.ok

    win45.pages["assistant"].send("hello")                              # real Assistant message
    qtbot.waitUntil(lambda: win45.state.assistant_state is AssistantState.IDLE, timeout=8000)
    assert win45.state.session.conversation[-1].source == "gemini"
    assert seen and all(t == 45 for _k, t in seen)


# ------------------------------------------------ alternative model --
def test_flash_lite_model_used_unchanged_and_logged(monkeypatch, caplog, no_proxy):  # noqa: F811
    import logging

    s = _settings_from_env(monkeypatch, GEMINI_MODEL="gemini-3.5-flash-lite", GEMINI_MAX_RETRIES="0")
    assert s.gemini_model == "gemini-3.5-flash-lite" and s.gemini_timeout_s == 45
    srv = _FakeGoogle("ok")
    try:
        with caplog.at_level(logging.INFO):
            r = GeminiClient(s, _real_sdk_factory(srv.url)).test_connection()
        assert r.ok and r.model == "gemini-3.5-flash-lite"
        assert "gemini-3.5-flash-lite:generateContent" in srv.requests[0]["path"]
        assert srv.requests[0]["headers"].get("X-Server-Timeout") == "45"
        assert "model=gemini-3.5-flash-lite" in caplog.text and FAKE_KEY not in caplog.text
    finally:
        srv.close()


def test_switch_back_to_38_flash_is_one_setting(win45, qtbot):
    from ai.assistant_engine import gemini_badge

    win45.state.update_settings(gemini_api_key=FAKE_KEY, gemini_model="gemini-3.5-flash-lite")
    page = win45.pages["settings"]
    page.load_from_state()
    assert page.model_name.text() == "gemini-3.5-flash-lite"
    assert page.model_name.completer().model().stringList() == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    good = GeminiClient(win45.state.settings, factory_for(FakeSDK("OK"))).test_connection()
    assert gemini_badge(win45.state.settings, good)[0] == "Gemini connected · gemini-3.5-flash-lite"
    win45.state.update_settings(gemini_model="gemini-3.8-flash")
    assert win45.state.gemini_last is None  # the other model is not verified until it succeeds itself


def test_env_example_keeps_both_models():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "GEMINI_MODEL=gemini-3.8-flash\n" in text and "# GEMINI_MODEL=gemini-3.5-flash-lite" in text
