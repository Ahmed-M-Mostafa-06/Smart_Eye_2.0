"""Google Gemini connection for the AI Assistant (official ``google-genai`` SDK).

Rules this module enforces:

* Gemini only **explains** the current session. Predictions, scores and Grad-CAM come from the
  team's retinal model (or clearly-labelled MOCK data until it is delivered) and are never
  produced or changed here.
* Only text is sent: the sanitised session context, the question and a few previous turns.
  No image pixels, no file paths, no API key, no personal data (``sanitize_context``).
* The API key comes from the environment (``.env``) and never appears in a log line, an error
  message or a result (``redact``).
* No method raises: every outcome is a :class:`GeminiResult` with a status the UI can show.
* "Connected" is only reported after a real ``generate_content`` request succeeded.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

log = logging.getLogger(__name__)

# Model IDs verified against https://ai.google.dev/gemini-api/docs/models (2026-12-06):
# gemini-3.8-flash is listed as Stable; thinking levels low | medium | high (default medium).
# gemini-3.5-flash-lite (checked 2026-12-06): Stable; thinking levels minimal | low | medium | high (default minimal).
VERIFIED_MODELS = {"gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
                   "gemini-4-argon"}
MAX_HISTORY_TURNS = 6
MAX_QUESTION_CHARS = 2000
RETRY_HTTP = {408, 429, 500, 502, 503, 504}


class GeminiStatus(str, Enum):
    OK = "ok"
    NOT_CONFIGURED = "not_configured"
    INVALID_KEY = "invalid_key"
    PERMISSION = "permission_denied"
    MODEL_NOT_FOUND = "model_not_found"
    BAD_REQUEST = "bad_request"
    QUOTA = "quota_or_rate_limit"
    TIMEOUT = "timeout"                    # no HTTP answer at all within the client timeout
    SERVER_DEADLINE = "server_deadline"    # Google answered 504 DEADLINE_EXCEEDED: generation too slow
    OVERLOADED = "model_overloaded"        # Google answered 503 UNAVAILABLE ("high demand")
    NETWORK = "network"
    SERVER = "server_error"
    EMPTY = "empty_or_blocked"
    SDK_MISSING = "sdk_missing"
    ERROR = "error"


RETRYABLE = {GeminiStatus.QUOTA, GeminiStatus.TIMEOUT, GeminiStatus.NETWORK, GeminiStatus.SERVER,
             GeminiStatus.SERVER_DEADLINE, GeminiStatus.OVERLOADED}
# Repeating a request that already used the whole deadline mostly doubles the wait: retry it once at most.
MAX_DEADLINE_RETRIES = 1
# Never keep the user waiting longer than this many timeouts in total (all attempts + back-off).
BUDGET_TIMEOUTS = 2.0

USER_MESSAGES = {
    GeminiStatus.NOT_CONFIGURED: "No GEMINI_API_KEY in .env.",
    GeminiStatus.INVALID_KEY: "The API key was rejected by Google (invalid key). Check GEMINI_API_KEY in .env.",
    GeminiStatus.PERMISSION: "Google refused the request (permission denied, blocked or leaked key, or the "
                             "project has no access). Create a new key in Google AI Studio.",
    GeminiStatus.MODEL_NOT_FOUND: "Model '{model}' was not found for this key. Check GEMINI_MODEL — the app does "
                                  "not change it automatically.",
    GeminiStatus.BAD_REQUEST: "Google rejected the request (bad request).",
    GeminiStatus.QUOTA: "Quota or rate limit reached (429). Wait a minute or check your plan in AI Studio.",
    GeminiStatus.TIMEOUT: "No answer from Google within {timeout} s (client timeout: network or proxy did not "
                          "deliver a response).",
    GeminiStatus.SERVER_DEADLINE: "Google received the request (network and API key are fine) but '{model}' did "
                                  "not finish within the {timeout} s deadline (HTTP 504 DEADLINE_EXCEEDED). The "
                                  "model is slow or overloaded right now.",
    GeminiStatus.OVERLOADED: "'{model}' is overloaded right now (HTTP 503: high demand at Google). Network and "
                             "API key are fine. Try again in a few minutes.",
    GeminiStatus.NETWORK: "No connection to Google (network error). Check the internet connection.",
    GeminiStatus.SERVER: "Gemini service error ({code}). Try again later.",
    GeminiStatus.EMPTY: "Gemini returned no text (empty or blocked answer).",
    GeminiStatus.SDK_MISSING: "The google-genai library is not installed. Run SETUP.bat.",
    GeminiStatus.ERROR: "Unexpected error talking to Gemini ({kind}).",
}


@dataclass(frozen=True)
class GeminiResult:
    ok: bool
    status: GeminiStatus
    text: str = ""
    message: str = ""        # safe to show and log: never contains the key
    model: str = ""
    latency_ms: int = 0
    attempts: int = 0
    http_code: int | None = None


# ------------------------------------------------------------- secrets --
_KEY_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),                       # Google API key format
    re.compile(r"(?i)(key|api[_-]?key|x-goog-api-key)\s*[=:]\s*['\"]?[^\s'\"&,}]+"),
]


def redact(text: Any, secret: str = "") -> str:
    s = str(text)
    if secret:
        s = s.replace(secret, "[hidden]")
    for pat in _KEY_PATTERNS:
        s = pat.sub(lambda m: (m.group(1) + "=[hidden]") if m.lastindex else "[hidden]", s)
    return s


# ------------------------------------------------------------- privacy --
_FORBIDDEN_KEYS = re.compile(r"(?i)(path|file|dir|image_bytes|pixels|base64|api_?key|token|patient)")
_PATHLIKE = re.compile(r"""(^[A-Za-z]:[\\/])|(^\\\\)|(^/[^/\s]+/)|([\\/][^\\/\s]+\.(png|jpe?g|bmp|tiff?|gif|webp|
                           dcm|npy|json|txt|glb|keras|h5|onnx|pt|pth)$)""", re.X | re.I)


def sanitize_context(value: Any, _depth: int = 0) -> Any:
    """Keep only plain session facts. Drops keys that look like paths/files/secrets, string
    values that look like file paths, raw bytes, and anything nested too deep."""
    if _depth > 6:
        return None
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if _FORBIDDEN_KEYS.search(str(k)):
                continue
            cv = sanitize_context(v, _depth + 1)
            if cv is not None:
                out[str(k)] = cv
        return out
    if isinstance(value, (list, tuple)):
        return [c for c in (sanitize_context(v, _depth + 1) for v in value) if c is not None]
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None
    if isinstance(value, str):
        if _PATHLIKE.search(value.strip()):
            return None
        return value[:500]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:200]


SYSTEM_INSTRUCTION = """You are the voice assistant of SMART EYE 2.0, a university EDUCATIONAL prototype that screens \
retinal fundus images with a custom deep-learning model. It is NOT a medical device.

What you do:
- Explain ONLY the session data given in SESSION_CONTEXT (image quality, label scores, thresholds, \
whether Grad-CAM exists) and how to use the app.
- The numbers come from the team's own retinal model. Never invent, estimate, round differently or change scores, \
labels, thresholds or Grad-CAM findings. If something is not in SESSION_CONTEXT, say it is not available.
- If results_are_mock_demo_data is true, say clearly that these are demo numbers, not real model output.
- A sigmoid score is a model output between 0 and 1, not a medical probability. If a threshold is missing, \
say that the team has not confirmed thresholds yet, so no label is marked positive.
- Grad-CAM shows which image regions influenced the model; it is not proof of disease location.

What you never do:
- No diagnosis, no treatment or medication advice, no urgency judgements. For any medical decision, \
recommend a qualified eye-care professional.
- Do not ask for or repeat personal data.

Style: answer in the same language as the question (Arabic or English). Your answer is read aloud by a \
text-to-speech voice inside a hologram box, so use plain sentences only: no markdown, no bullet symbols, \
no emojis, no tables. Keep it under 90 words unless the user asks for more detail."""


def build_contents(question: str, context: dict[str, Any], history: list[tuple[str, str]]) -> list[dict]:
    """Gemini ``contents``: previous turns (text only) + this turn with the sanitised context."""
    contents: list[dict] = []
    for role, text in history[-MAX_HISTORY_TURNS:]:
        if text.strip():
            contents.append({"role": "user" if role == "user" else "model", "parts": [{"text": text[:1500]}]})
    ctx_json = json.dumps(sanitize_context(context or {}), ensure_ascii=False, indent=1)
    turn = f"SESSION_CONTEXT (JSON):\n{ctx_json}\n\nQUESTION:\n{question.strip()[:MAX_QUESTION_CHARS]}"
    contents.append({"role": "user", "parts": [{"text": turn}]})
    return contents


# ------------------------------------------------------- error mapping --
def _exc_chain_names(exc: BaseException) -> list[str]:
    names: list[str] = []
    seen = 0
    e: BaseException | None = exc
    while e is not None and seen < 6:
        names += [c.__name__ for c in type(e).__mro__]
        e = e.__cause__ or e.__context__
        seen += 1
    return names


def classify(exc: BaseException) -> tuple[GeminiStatus, int | None]:
    code = getattr(exc, "code", None)
    if isinstance(code, int) and 100 <= code < 600:
        status = str(getattr(exc, "status", "") or "").upper()
        text = f"{getattr(exc, 'message', '')} {exc}".lower()
        if code == 400 and ("api key" in text or "api_key_invalid" in text):
            return GeminiStatus.INVALID_KEY, code
        if code == 401:
            return GeminiStatus.INVALID_KEY, code
        if code == 403 or status == "PERMISSION_DENIED":
            return GeminiStatus.PERMISSION, code
        if code == 404:
            return GeminiStatus.MODEL_NOT_FOUND, code
        if code == 429 or status == "RESOURCE_EXHAUSTED":
            return GeminiStatus.QUOTA, code
        if code == 504 or status == "DEADLINE_EXCEEDED":
            return GeminiStatus.SERVER_DEADLINE, code
        if code == 408:
            return GeminiStatus.TIMEOUT, code
        if code == 503 or status == "UNAVAILABLE":
            return GeminiStatus.OVERLOADED, code
        if code >= 500:
            return GeminiStatus.SERVER, code
        return GeminiStatus.BAD_REQUEST, code
    names = _exc_chain_names(exc)
    if any("Timeout" in n for n in names):
        return GeminiStatus.TIMEOUT, None
    if any(n in names for n in ("ConnectError", "NetworkError", "ConnectionError", "RemoteProtocolError",
                                "ProxyError", "ReadError", "WriteError", "gaierror", "SSLError")) or \
            isinstance(exc, OSError):
        return GeminiStatus.NETWORK, None
    return GeminiStatus.ERROR, None


# --------------------------------------------------------------- client --
def _default_factory(api_key: str, timeout_s: int) -> Any:
    from google import genai
    from google.genai import types

    # SDK retries off: this module retries itself (only for transient errors) so it can report attempts.
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(
        timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)))


class GeminiClient:
    """Thread-safe enough for one request at a time from a worker thread."""

    def __init__(self, settings: Any, client_factory: Callable[[str, int], Any] | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
        self.settings = settings
        self._factory = client_factory or _default_factory
        self._sleep = sleep
        self._clock = clock
        self._client: Any = None
        self._client_sig: tuple | None = None

    # The key is used here only; it is never stored anywhere else or logged.
    def _sdk(self) -> Any:
        sig = (hash(self.settings.gemini_api_key), self.settings.gemini_timeout_s)
        if self._client is None or sig != self._client_sig:
            self._client = self._factory(self.settings.gemini_api_key, self.settings.gemini_timeout_s)
            self._client_sig = sig
        return self._client

    def _config(self, *, short: bool = False) -> Any:
        from google.genai import types

        level = "low" if short else (self.settings.gemini_thinking_level or "medium")
        return types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            thinking_config=types.ThinkingConfig(thinking_level=level),
            # no tools are used: switch off automatic function calling (and its log noise)
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

    def _fail(self, status: GeminiStatus, code: int | None = None, kind: str = "", attempts: int = 0,
              started: float | None = None) -> GeminiResult:
        msg = USER_MESSAGES[status].format(model=self.settings.gemini_model, timeout=self.settings.gemini_timeout_s,
                                           code=code or "?", kind=kind or "unknown")
        return GeminiResult(False, status, "", redact(msg, self.settings.gemini_api_key), self.settings.gemini_model,
                            int((time.monotonic() - started) * 1000) if started else 0, attempts, code)

    def _request(self, contents: Any, config: Any, max_retries: int | None = None) -> GeminiResult:
        s = self.settings
        if not s.gemini_api_key:
            return self._fail(GeminiStatus.NOT_CONFIGURED)
        started = time.monotonic()
        try:
            sdk = self._sdk()
        except ImportError:
            return self._fail(GeminiStatus.SDK_MISSING, started=started)
        except Exception as exc:  # noqa: BLE001 — never let the key or a traceback escape
            st, code = classify(exc)
            log.warning("Gemini client setup failed: %s", redact(f"{type(exc).__name__}: {exc}", s.gemini_api_key))
            return self._fail(st, code, type(exc).__name__, 0, started)
        retries = s.gemini_max_retries if max_retries is None else min(max_retries, s.gemini_max_retries)
        max_attempts = max(1, int(retries) + 1)
        budget_end = self._clock() + BUDGET_TIMEOUTS * max(1, s.gemini_timeout_s)
        deadline_retries = 0
        last: tuple[GeminiStatus, int | None, str] = (GeminiStatus.ERROR, None, "")
        attempt = 0
        for attempt in range(1, max_attempts + 1):
            t0 = self._clock()
            log.info("Gemini request -> model=%s deadline=%ds attempt %d/%d", s.gemini_model, s.gemini_timeout_s,
                     attempt, max_attempts)
            try:
                resp = sdk.models.generate_content(model=s.gemini_model, contents=contents, config=config)
                text = (getattr(resp, "text", None) or "").strip()
                if not text:
                    return self._fail(GeminiStatus.EMPTY, None, "", attempt, started)
                ms = int((time.monotonic() - started) * 1000)
                log.info("Gemini answered · model=%s in %d ms (attempt %d)", s.gemini_model, ms, attempt)
                return GeminiResult(True, GeminiStatus.OK, text, "Connected", s.gemini_model, ms, attempt, 200)
            except Exception as exc:  # noqa: BLE001
                st, code = classify(exc)
                last = (st, code, type(exc).__name__)
                log.warning("Gemini request failed · model=%s (attempt %d/%d, %.1f s): %s [%s]", s.gemini_model,
                            attempt, max_attempts, self._clock() - t0, st.value,
                            redact(f"{type(exc).__name__}: {str(exc)[:300]}", s.gemini_api_key))
                if st not in RETRYABLE or attempt == max_attempts:
                    break
                if st is GeminiStatus.SERVER_DEADLINE:
                    deadline_retries += 1
                    if deadline_retries > MAX_DEADLINE_RETRIES:
                        log.info("Not retrying again: two requests in a row hit the %d s deadline",
                                 s.gemini_timeout_s)
                        break
                pause = min(8.0, 0.8 * 2 ** (attempt - 1)) + random.uniform(0, 0.4)
                if self._clock() + pause + min(s.gemini_timeout_s, 10) > budget_end:
                    log.info("Not retrying: the time budget (%.0f s) would be exceeded",
                             BUDGET_TIMEOUTS * s.gemini_timeout_s)
                    break
                self._sleep(pause)
        return self._fail(last[0], last[1], last[2], attempt, started)

    # ------------------------------------------------------------- API --
    def test_connection(self) -> GeminiResult:
        """One real, tiny generate_content call (a models.list call would not prove inference works)."""
        from_import = self._config_or_error(short=True)
        if isinstance(from_import, GeminiResult):
            return from_import
        return self._request([{"role": "user", "parts": [{"text": "Connection test. Reply with exactly: OK"}]}],
                             from_import, max_retries=1)  # a test should answer quickly, not after minutes

    def ask(self, question: str, context: dict[str, Any], history: list[tuple[str, str]] | None = None) -> GeminiResult:
        cfg = self._config_or_error()
        if isinstance(cfg, GeminiResult):
            return cfg
        return self._request(build_contents(question, context, history or []), cfg)

    def _config_or_error(self, short: bool = False) -> Any:
        if not self.settings.gemini_api_key:
            return self._fail(GeminiStatus.NOT_CONFIGURED)
        try:
            return self._config(short=short)
        except ImportError:
            return self._fail(GeminiStatus.SDK_MISSING)
