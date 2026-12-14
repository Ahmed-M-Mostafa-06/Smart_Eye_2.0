"""Display protocol v1 — JSON messages between the desktop app and the display page.

Server -> display
    welcome      {client_id, server, protocol}
    state        {scene, auto, app_phase, assistant_state}
    data         {session_id, is_mock, quality, scores:[{code,name,score}] | null}
    calibration  {rotation, flip_h, flip_v, scale, offset_x_mm, offset_y_mm, brightness, show_safe_area}
    identify     {}
    ping         {t}
    speak        {id, text, lang: "ar"|"en", rate, volume, audible: "display"|"assistant"|"none"}
    stop_speech  {}
    voice        {volume, rate}

Display -> server
    hello              {token, role: "display"|"preview", screen:{w,h,dpr}, ua}
    pong               {t}
    status             {fullscreen, fps, scene, visible}
    calibration_update {...partial calibration from the tablet's own controls}
    exit_calibration   {}
    speech_event       {id, event: start|end|error|warning, detail}
    avatar_status      {status, error, capabilities, bbox_mm, fps, rendered, voices, ...}

Roles: "display" (tablet in the box), "preview" (Studio preview, silent), "assistant" (PC AI Assistant avatar).

Scenes are fixed so a new scene module can be added without touching the
transport: retina, analysis, results, assistant, calibration, blackout.
"""

from __future__ import annotations

import json
from typing import Any

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 64 * 1024
SCENES = ("retina", "analysis", "results", "assistant", "calibration", "blackout")
CONTENT_SCENES = SCENES[:4]
ROLES = ("display", "preview", "assistant")
CLIENT_TYPES = {"hello", "pong", "status", "calibration_update", "exit_calibration", "speech_event", "avatar_status"}
SERVER_TYPES = {"welcome", "state", "data", "calibration", "identify", "ping", "speak", "stop_speech", "voice"}
SPEECH_EVENTS = {"start", "end", "error", "warning"}


class ProtocolError(ValueError):
    pass


def encode(msg_type: str, **payload: Any) -> str:
    if msg_type not in SERVER_TYPES:
        raise ProtocolError(f"unknown server message type: {msg_type}")
    return json.dumps({"v": PROTOCOL_VERSION, "type": msg_type, **payload}, separators=(",", ":"))


def decode_client(raw: str) -> dict[str, Any]:
    """Parse and validate a message from a display. Raises ProtocolError."""
    if len(raw.encode("utf-8", "ignore")) > MAX_MESSAGE_BYTES:
        raise ProtocolError("message too large")
    try:
        msg = json.loads(raw)
    except ValueError as exc:
        raise ProtocolError("invalid JSON") from exc
    if not isinstance(msg, dict):
        raise ProtocolError("message must be an object")
    if msg.get("v") != PROTOCOL_VERSION:
        raise ProtocolError(f"unsupported protocol version: {msg.get('v')!r}")
    t = msg.get("type")
    if t not in CLIENT_TYPES:
        raise ProtocolError(f"unknown message type: {t!r}")
    if t == "hello":
        if not isinstance(msg.get("token"), str):
            raise ProtocolError("hello requires a token")
        if msg.get("role", "display") not in ROLES:
            raise ProtocolError("invalid role")
        scr = msg.get("screen", {})
        if not isinstance(scr, dict):
            raise ProtocolError("screen must be an object")
    if t == "calibration_update" and not isinstance(msg.get("calibration"), dict):
        raise ProtocolError("calibration_update requires a calibration object")
    if t == "speech_event" and (not isinstance(msg.get("id"), str) or msg.get("event") not in SPEECH_EVENTS):
        raise ProtocolError("speech_event requires id and a known event")
    return msg


ARABIC = __import__("re").compile(r"[\u0600-\u06FF]")


def detect_lang(text: str) -> str:
    """'ar' when the text contains Arabic letters, else 'en' (the NLP lip-sync supports both)."""
    return "ar" if ARABIC.search(text or "") else "en"


def data_payload(session: Any) -> dict[str, Any]:
    """Session -> 'data' payload. Uses the stored scores verbatim; never invents values."""
    if session is None:
        return {"session_id": None, "is_mock": False, "quality": None, "scores": None}
    pred = getattr(session, "prediction", None)
    quality = getattr(session, "quality", None)
    return {
        "session_id": session.session_id,
        "is_mock": bool(session.is_mock),
        "quality": quality.status.value if quality else None,
        "scores": None if pred is None else [
            {"code": lp.code, "name": lp.name, "score": lp.score} for lp in pred.labels
        ],
    }
