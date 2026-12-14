"""Find out WHERE a Gemini request fails: DNS, TCP, TLS, API key / model, or response generation.

    python tools/gemini_diagnose.py            (or tools\\windows\\DIAGNOSE_GEMINI.bat)

Steps (each timed):
  1. environment: Python, SDK, proxy settings (host only), key present (never printed)
  2. DNS lookup of generativelanguage.googleapis.com
  3. TCP connection to port 443
  4. TLS handshake + certificate issuer (detects antivirus / proxy TLS inspection)
  5. API key + model check without generation (REST models.get)
  6. one minimal generateContent with the app's timeout (reproduces the app)
  7. the same request with a 120 s deadline (measures the real generation time)
  8. the same request on gemini-3.5-flash-lite (comparison only; the app setting is NOT changed)

The report is printed and saved to %LOCALAPPDATA%\\SMART_EYE_2\\logs\\gemini_diagnostic.txt.
The API key is never printed or written: every line goes through redact().
"""

from __future__ import annotations

import json
import platform
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai.gemini_client import GeminiClient, GeminiStatus, redact  # noqa: E402
from config.paths import app_paths  # noqa: E402
from config.settings import load_settings  # noqa: E402

HOST = "generativelanguage.googleapis.com"
COMPARE_MODEL = "gemini-3.5-flash-lite"   # listed as Stable in the official model list (checked 2026-12-06)
LONG_DEADLINE_S = 120
GOOGLE_CA_HINTS = ("Google Trust Services", "GTS", "Google Internet Authority")


@dataclass
class Step:
    name: str
    ok: bool | None = None
    seconds: float = 0.0
    detail: str = ""
    data: dict[str, Any] = field(default_factory=dict)


class Report:
    def __init__(self, secret: str) -> None:
        self.secret = secret
        self.steps: list[Step] = []
        self.lines: list[str] = []

    def say(self, text: str = "") -> None:
        safe = redact(text, self.secret)
        self.lines.append(safe)
        print(safe, flush=True)

    def add(self, step: Step) -> Step:
        self.steps.append(step)
        mark = {True: "[ OK ]", False: "[FAIL]", None: "[INFO]"}[step.ok]
        self.say(f"{mark} {step.name:<34} {step.seconds:6.2f} s  {step.detail}")
        return step


def timed(fn: Callable[[], Any]) -> tuple[Any, float, BaseException | None]:
    t = time.monotonic()
    try:
        return fn(), time.monotonic() - t, None
    except BaseException as exc:  # noqa: BLE001 — every failure is part of the diagnosis
        return None, time.monotonic() - t, exc


# ------------------------------------------------------------------ steps --
def step_environment(rep: Report, s: Any) -> None:
    try:
        import google.genai as g
        sdk = g.__version__
    except Exception as exc:  # noqa: BLE001
        sdk = f"not importable ({type(exc).__name__})"
    import os

    env_proxies = {k: v for k, v in os.environ.items() if k.lower() in ("http_proxy", "https_proxy", "all_proxy")}
    # on Windows this includes the Internet Options (registry) proxy
    sys_proxies = {k: v for k, v in urllib.request.getproxies().items() if k in ("http", "https", "all")}

    def host_only(url: str) -> str:
        return url.split("@")[-1]  # drop user:password@ if present

    rep.add(Step("Environment", None, 0, f"Python {platform.python_version()} · google-genai {sdk} · "
                                          f"{platform.system()} {platform.release()}"))
    rep.add(Step("API key", s.gemini_configured, 0,
                 (f"present, {len(s.gemini_api_key)} chars (value hidden; validity is checked by Google in the "
                  "'API key + model' step)") if s.gemini_configured
                 else "MISSING in .env"))
    rep.add(Step("Model / timeout / retries", None, 0,
                 f"{s.gemini_model} · {s.gemini_timeout_s} s · {s.gemini_max_retries} retries · "
                 f"thinking {s.gemini_thinking_level}"))
    rep.add(Step("Proxy (environment variables)", None, 0,
                 ", ".join(f"{k}={host_only(v)}" for k, v in env_proxies.items()) or "none"))
    rep.add(Step("Proxy (system / Windows)", None, 0,
                 ", ".join(f"{k}={host_only(v)}" for k, v in sys_proxies.items()) or "none"))


def step_dns(rep: Report) -> list[str]:
    res, sec, exc = timed(lambda: socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM))
    if exc:
        rep.add(Step("DNS lookup", False, sec, f"{type(exc).__name__}: {exc}"))
        return []
    ips = sorted({r[4][0] for r in res})
    rep.add(Step("DNS lookup", True, sec, ", ".join(ips[:4])))
    return ips


def step_tcp(rep: Report) -> bool:
    res, sec, exc = timed(lambda: socket.create_connection((HOST, 443), timeout=10))
    if exc:
        rep.add(Step("TCP connect :443", False, sec, f"{type(exc).__name__}: {exc} (firewall / no internet?)"))
        return False
    res.close()
    rep.add(Step("TCP connect :443", True, sec))
    return True


def _issuer(cert: dict) -> str:
    parts = dict(x[0] for x in cert.get("issuer", ()))
    return parts.get("organizationName") or parts.get("commonName") or "?"


def step_tls(rep: Report) -> bool:
    def handshake():
        ctx = ssl.create_default_context()  # Windows: system certificate store
        with socket.create_connection((HOST, 443), timeout=10) as raw, \
                ctx.wrap_socket(raw, server_hostname=HOST) as tls:
            return tls.version(), tls.getpeercert()

    res, sec, exc = timed(handshake)
    if exc:
        rep.add(Step("TLS handshake", False, sec, f"{type(exc).__name__}: {exc}"))
        return False
    version, cert = res
    issuer = _issuer(cert)
    google = any(h in issuer for h in GOOGLE_CA_HINTS)
    rep.add(Step("TLS handshake", True, sec, f"{version}, certificate issuer: {issuer}" +
                 ("" if google else "  <-- NOT Google: antivirus/proxy is inspecting HTTPS")))
    return True


def step_model_get(rep: Report, s: Any) -> int | None:
    """API key + model check without any generation."""
    url = f"https://{HOST}/v1/models/{s.gemini_model}"
    req = urllib.request.Request(url, headers={"x-goog-api-key": s.gemini_api_key})

    def call():
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")

    res, sec, exc = timed(call)
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body = json.loads(exc.read() or b"{}").get("error", {})
        except ValueError:
            body = {}
        rep.add(Step("API key + model (no generation)", False, sec,
                     f"HTTP {exc.code} {body.get('status', '')}: {str(body.get('message', ''))[:160]}"))
        return exc.code
    if exc:
        rep.add(Step("API key + model (no generation)", False, sec, f"{type(exc).__name__}: {exc}"))
        return None
    status, body = res
    rep.add(Step("API key + model (no generation)", True, sec,
                 f"HTTP {status} · key accepted · model '{body.get('name', s.gemini_model)}' exists"))
    return status


def step_generate(rep: Report, s: Any, name: str, **override: Any) -> Any:
    import dataclasses

    cfg = dataclasses.replace(s, gemini_max_retries=0, **override)
    r = GeminiClient(cfg).test_connection()
    detail = f"{cfg.gemini_model}, deadline {cfg.gemini_timeout_s} s -> "
    detail += f"answer {r.text[:20]!r}" if r.ok else f"{r.status.value} (HTTP {r.http_code or '-'})"
    rep.add(Step(name, r.ok, r.latency_ms / 1000, detail, {"status": r.status.value, "code": r.http_code}))
    return r


# --------------------------------------------------------------- verdict --
def conclude(rep: Report, s: Any, *, dns: bool, tcp: bool, tls: bool, model_get: int | None,
             app: Any, long: Any, compare: Any) -> str:
    if not s.gemini_configured:
        return "GEMINI_API_KEY is missing in .env."
    if not dns:
        return "DNS: the computer cannot resolve generativelanguage.googleapis.com (internet / DNS problem)."
    if not tcp:
        return "TCP: port 443 to Google is blocked (firewall, antivirus or network)."
    if not tls:
        return "TLS: the HTTPS handshake fails (proxy / antivirus certificate or system clock)."
    if model_get in (400, 401):
        return "API key: Google rejects the key. Create a new key in Google AI Studio and put it in .env."
    if model_get == 403:
        return "API key / project: permission denied (blocked or leaked key, or no access for this project)."
    if model_get == 404:
        return f"Model: '{s.gemini_model}' is not available for this key. Check GEMINI_MODEL."
    if app is not None and app.ok:
        return f"Gemini works now with the app settings ({app.latency_ms / 1000:.1f} s)."
    slow = app is not None and app.status in (GeminiStatus.SERVER_DEADLINE, GeminiStatus.OVERLOADED,
                                              GeminiStatus.TIMEOUT)
    if slow and long is not None and long.ok:
        need = long.latency_ms / 1000
        proposal = min(90, max(45, int(need * 1.5 + 0.999)))
        if need > s.gemini_timeout_s:
            return (f"Slow generation: network, TLS and key are fine; '{s.gemini_model}' needed {need:.1f} s, more "
                    f"than the {s.gemini_timeout_s} s timeout. Proposal: GEMINI_TIMEOUT_SECONDS={proposal}.")
        return (f"Deadline too tight under load: network, TLS and key are fine. With a {s.gemini_timeout_s} s "
                f"deadline Google gave up ({app.status.value}), but with a {LONG_DEADLINE_S} s deadline the same "
                f"request was answered in {need:.1f} s. Google needs headroom above the generation time when the "
                f"model is busy. Proposal: GEMINI_TIMEOUT_SECONDS={proposal}.")
    if slow and compare is not None and compare.ok:
        return (f"Model capacity: network, TLS and key are fine and {COMPARE_MODEL} answers in "
                f"{compare.latency_ms / 1000:.1f} s, but '{s.gemini_model}' does not finish even with a "
                f"{LONG_DEADLINE_S} s deadline (Google returns 504/503 = overloaded). This is on Google's side.")
    if slow:
        return ("Google side: network, TLS and key are fine, but generation fails on every model tried "
                "(504/503). Possible project-wide throttling; check quota/billing in AI Studio and retry later.")
    return f"Generation failed: {app.status.value if app else 'unknown'} — see the lines above."


def main(argv: list[str] | None = None) -> int:
    s = load_settings()
    rep = Report(s.gemini_api_key)
    rep.say("SMART EYE 2.0 - Gemini connection diagnostic  " + time.strftime("%Y-%m-%d %H:%M:%S"))
    rep.say("The API key is never shown. This takes up to about 3 minutes.")
    rep.say("")
    step_environment(rep, s)
    ips = step_dns(rep)
    tcp = bool(ips) and step_tcp(rep)
    tls = tcp and step_tls(rep)
    model_get = step_model_get(rep, s) if (tls and s.gemini_configured) else None
    app = long = compare = None
    if model_get == 200:
        app = step_generate(rep, s, "Generate (app settings)", gemini_thinking_level="low")
        if not app.ok:
            long = step_generate(rep, s, f"Generate ({LONG_DEADLINE_S} s deadline)", gemini_thinking_level="low",
                                 gemini_timeout_s=LONG_DEADLINE_S)
            if not long.ok:
                compare = step_generate(rep, s, f"Generate ({COMPARE_MODEL}, compare)", gemini_thinking_level="low",
                                        gemini_model=COMPARE_MODEL)
    verdict = conclude(rep, s, dns=bool(ips), tcp=tcp, tls=tls, model_get=model_get, app=app, long=long,
                       compare=compare)
    rep.say("")
    rep.say("RESULT: " + verdict)
    out = app_paths().logs / "gemini_diagnostic.txt"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(rep.lines) + "\n", encoding="utf-8")
        rep.say(f"Saved: {out}")
    except OSError as exc:
        rep.say(f"Could not save the report: {exc}")
    return 0 if (app is not None and app.ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
