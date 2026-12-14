"""Chooses who answers: Gemini when it works, the labelled demo responder otherwise."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from ai.gemini_client import GeminiClient, GeminiResult, GeminiStatus
from integration.mock_service import DEMO_PREFIX, mock_assistant_reply

SOURCE_GEMINI = "gemini"
SOURCE_DEMO = "demo"

SHORT_REASON = {
    GeminiStatus.NOT_CONFIGURED: "no API key",
    GeminiStatus.INVALID_KEY: "invalid API key",
    GeminiStatus.PERMISSION: "permission denied",
    GeminiStatus.MODEL_NOT_FOUND: "model not found",
    GeminiStatus.BAD_REQUEST: "bad request",
    GeminiStatus.QUOTA: "quota / rate limit",
    GeminiStatus.TIMEOUT: "timeout",
    GeminiStatus.SERVER_DEADLINE: "Google deadline exceeded (504)",
    GeminiStatus.OVERLOADED: "model overloaded (503)",
    GeminiStatus.NETWORK: "no network",
    GeminiStatus.SERVER: "Gemini server error",
    GeminiStatus.EMPTY: "empty answer",
    GeminiStatus.SDK_MISSING: "SDK not installed",
    GeminiStatus.ERROR: "error",
}


@dataclass(frozen=True)
class AssistantReply:
    text: str                 # what is stored in the chat (demo replies keep DEMO_PREFIX)
    spoken: str               # what the avatar says
    source: str               # "gemini" | "demo"
    gemini: GeminiResult      # outcome of the Gemini attempt (status NOT_CONFIGURED if no key)

    @property
    def note(self) -> str:
        if self.source == SOURCE_GEMINI:
            return self.gemini.model
        return SHORT_REASON.get(self.gemini.status, "unavailable")


def history_for_gemini(conversation: list[Any]) -> list[tuple[str, str]]:
    """Previous turns, text only. Demo replies are left out so Gemini never builds on them."""
    out = []
    for t in conversation:
        if t.role == "assistant" and (getattr(t, "source", "") != SOURCE_GEMINI or t.text.startswith(DEMO_PREFIX)):
            continue
        out.append((t.role, t.text))
    return out


class AssistantEngine:
    def __init__(self, client_factory: Callable[[str, int], Any] | None = None) -> None:
        self._factory = client_factory
        self._client: GeminiClient | None = None

    def client(self, settings: Any) -> GeminiClient:
        if self._client is None or self._client.settings is not settings:
            prev = self._client
            self._client = GeminiClient(settings, self._factory)
            if prev is not None and (prev.settings.gemini_api_key, prev.settings.gemini_timeout_s) == \
                    (settings.gemini_api_key, settings.gemini_timeout_s):
                self._client._client, self._client._client_sig = prev._client, prev._client_sig  # reuse HTTP client
        return self._client

    def reply(self, settings: Any, question: str, context: dict[str, Any],
              history: list[tuple[str, str]]) -> AssistantReply:
        result = self.client(settings).ask(question, context, history)
        if result.ok:
            return AssistantReply(result.text, result.text, SOURCE_GEMINI, result)
        demo = mock_assistant_reply(question, context)
        return AssistantReply(demo, demo[len(DEMO_PREFIX):], SOURCE_DEMO, result)

    def test_connection(self, settings: Any) -> GeminiResult:
        return self.client(settings).test_connection()


def gemini_badge(settings: Any, last: GeminiResult | None) -> tuple[str, str]:
    """(text, tone) shown on the Assistant page, sidebar and dashboard. 'Connected' only after a real
    request succeeded."""
    if not settings.gemini_configured:
        return "Demo replies — no Gemini API key", "mock"
    if last is None:
        return "Gemini key set — not verified yet", "info"
    if last.ok:
        return f"Gemini connected · {last.model}", "success"
    return f"Gemini unavailable ({SHORT_REASON.get(last.status, 'error')}) — demo fallback", "warning"
