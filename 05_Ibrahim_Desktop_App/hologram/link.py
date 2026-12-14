"""HologramLink — keeps every connected display in sync with the application.

Responsibilities (transport-independent, so scenes can evolve without touching it):
  * decide the effective scene (auto rules, manual choice, calibration, blackout)
  * push state / session data / calibration to the server
  * accept calibration changes made on the tablet itself, validate, save, re-broadcast
  * pairing token + display URLs
"""

from __future__ import annotations

import json
import logging
import secrets
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from config.paths import app_paths
from core.app_state import AppState
from hologram import protocol
from hologram.calibration import Calibration, CalibrationStore
from hologram.display_server import HologramServer
from hologram.hologram_controller import scene_for
from hologram.network import display_url, lan_addresses

PAIRING_FILE = "hologram_pairing.json"  # inside the per-user data folder (config/paths.py)
VOICE_DEFAULTS = {"volume": 0.9, "rate": 1.0}


def load_voice(path: Path) -> dict[str, float]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    out = dict(VOICE_DEFAULTS)
    for k, (lo, hi) in {"volume": (0.0, 1.0), "rate": (0.6, 1.5)}.items():
        try:
            out[k] = round(min(hi, max(lo, float(data.get(k, out[k])))), 2)
        except (TypeError, ValueError):
            pass
    return out


def load_or_create_token(path: Path | None = None, regenerate: bool = False) -> str:
    path = Path(path) if path is not None else app_paths().config / PAIRING_FILE
    if not regenerate and path.exists():
        try:
            tok = json.loads(path.read_text(encoding="utf-8")).get("token", "")
            if isinstance(tok, str) and len(tok) >= 8:
                return tok
        except (OSError, ValueError):
            pass
    tok = secrets.token_urlsafe(9)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"token": tok}), encoding="utf-8")
    return tok


class HologramLink(QObject):
    scene_changed = Signal(str)            # effective scene
    calibration_changed = Signal(object)   # Calibration
    clients_changed = Signal()
    server_state_changed = Signal(bool, str)   # running, mode ("local" | "lan")
    speech_event = Signal(str, str, str)       # id, event, detail — from the audible client only
    avatar_status_changed = Signal()
    voice_changed = Signal(object)

    def __init__(self, state: AppState, store: CalibrationStore | None = None,
                 pairing_path: Path | None = None, http_port: int = 8765, ws_port: int = 8766) -> None:
        super().__init__()
        self.state = state
        self.store = store or CalibrationStore()
        self.pairing_path = Path(pairing_path) if pairing_path is not None else app_paths().config / PAIRING_FILE
        self.calibration = self.store.load()
        self.token = load_or_create_token(self.pairing_path)
        self.server = HologramServer(self.token)
        self.http_port, self.ws_port = http_port, ws_port
        self.mode = "off"
        self.scene_mode = "auto"        # "auto" or a content scene
        self.blackout = False
        self.calibrating = False
        self._last_scene = ""
        self.voice_path = self.pairing_path.parent / "hologram_voice.json"
        self.voice = load_voice(self.voice_path)
        self.current_speech: dict[str, Any] | None = None
        self.avatar_status: dict[str, dict[str, Any]] = {}   # role -> latest report

        self.server.client_joined.connect(lambda _c: self.clients_changed.emit())
        self.server.client_left.connect(lambda _c: self.clients_changed.emit())
        self.server.client_updated.connect(lambda _c: self.clients_changed.emit())
        self.server.message.connect(self._on_message)
        state.phase_changed.connect(lambda _p: self.push_state())
        state.assistant_state_changed.connect(lambda _s: self.push_state())
        state.session_changed.connect(lambda _s: (self.push_data(), self.push_state()))

    # --------------------------------------------------------- server mode --
    def start(self, lan: bool) -> bool:
        ok = self.server.start("0.0.0.0" if lan else "127.0.0.1", self.http_port, self.ws_port)
        self.mode = ("lan" if lan else "local") if ok else "off"
        if ok:
            self.http_port, self.ws_port = self.server.http_port, self.server.ws_port
            self._refresh_snapshot()
        self.server_state_changed.emit(ok, self.mode)
        return ok

    def stop(self) -> None:
        self.server.stop()
        self.mode = "off"
        self.server_state_changed.emit(False, self.mode)

    def regenerate_token(self) -> str:
        self.token = load_or_create_token(self.pairing_path, regenerate=True)
        self.server.token = self.token
        if self.server.running:  # disconnect everyone paired with the old token
            self.start(self.mode == "lan")
        return self.token

    def preview_url(self, view: str = "tablet") -> str:
        return f"http://127.0.0.1:{self.http_port}/display?t={self.token}&preview=1&view={view}"

    def tablet_urls(self) -> list[tuple[str, str]]:
        """[(label, url)] for every LAN address, hotspot first."""
        return [(a.label, display_url(a.ip, self.http_port, self.token)) for a in lan_addresses()]

    def usb_url(self) -> str:
        return display_url("localhost", self.http_port, self.token)

    # -------------------------------------------------------------- scenes --
    @property
    def effective_scene(self) -> str:
        if self.blackout:
            return "blackout"
        if self.calibrating:
            return "calibration"
        if self.scene_mode == "auto":
            return scene_for(self.state.phase, self.state.assistant_state)
        return self.scene_mode

    def set_scene_mode(self, mode: str) -> None:
        if mode != "auto" and mode not in protocol.CONTENT_SCENES:
            raise ValueError(f"unknown scene {mode}")
        self.scene_mode = mode
        self.push_state()

    def set_blackout(self, on: bool) -> None:
        self.blackout = on
        self.push_state()

    def set_calibrating(self, on: bool) -> None:
        self.calibrating = on
        self.push_state()

    def identify(self) -> int:
        return self.server.broadcast(protocol.encode("identify"))

    # --------------------------------------------------------- calibration --
    def update_calibration(self, cal: Calibration, save: bool = True) -> None:
        self.calibration = Calibration.from_dict(cal.to_dict())
        if save:
            self.store.save(self.calibration)
        self._send(protocol.encode("calibration", **self.calibration.to_dict()))
        self.calibration_changed.emit(self.calibration)

    def adjust_calibration(self, **changes: Any) -> None:
        self.update_calibration(self.calibration.adjusted(**changes))

    # ------------------------------------------------------------- pushing --
    def _state_msg(self) -> str:
        return protocol.encode("state", scene=self.effective_scene, auto=self.scene_mode == "auto",
                               app_phase=self.state.phase.value, assistant_state=self.state.assistant_state.value)

    def _data_msg(self) -> str:
        return protocol.encode("data", **protocol.data_payload(self.state.session))

    def _refresh_snapshot(self) -> None:
        self.server.set_snapshot([protocol.encode("calibration", **self.calibration.to_dict()),
                                  protocol.encode("voice", **self.voice), self._data_msg(), self._state_msg()])

    # --------------------------------------------------------------- voice --
    def set_voice(self, volume: float | None = None, rate: float | None = None) -> None:
        if volume is not None:
            self.voice["volume"] = round(min(1.0, max(0.0, float(volume))), 2)
        if rate is not None:
            self.voice["rate"] = round(min(1.5, max(0.6, float(rate))), 2)
        self.voice_path.parent.mkdir(parents=True, exist_ok=True)
        self.voice_path.write_text(json.dumps(self.voice), encoding="utf-8")
        self._send(protocol.encode("voice", **self.voice))
        self.voice_changed.emit(dict(self.voice))

    def speak(self, text: str, lang: str | None = None) -> tuple[str, str]:
        """Send a reply to every client. Sound plays on the tablet (role 'display') when one is
        connected; every other client only moves the lips. Returns (speech_id, audible_role)."""
        import uuid

        sid = uuid.uuid4().hex[:10]
        audible = "display" if self.server.displays() else "none"
        lang = lang or protocol.detect_lang(text)
        self.current_speech = {"id": sid, "audible": audible, "text": text}
        self.server.broadcast(protocol.encode("speak", id=sid, text=text, lang=lang, rate=self.voice["rate"],
                                              volume=self.voice["volume"], audible=audible))
        return sid, audible

    def stop_speech(self) -> None:
        self.current_speech = None
        self.server.broadcast(protocol.encode("stop_speech"))

    def _send(self, text: str) -> None:
        self._refresh_snapshot()
        self.server.broadcast(text)

    def push_state(self) -> None:
        self._send(self._state_msg())
        scene = self.effective_scene
        if scene != self._last_scene:
            self._last_scene = scene
            self.scene_changed.emit(scene)

    def push_data(self) -> None:
        self._send(self._data_msg())

    def _on_message(self, cid: str, msg: dict[str, Any]) -> None:
        role = self.server.role_of(cid)
        if msg["type"] == "avatar_status":
            self.avatar_status[role or "?"] = {k: v for k, v in msg.items() if k not in ("v", "type")}
            self.avatar_status_changed.emit()
            return
        if msg["type"] == "speech_event":
            cur = self.current_speech
            if cur and msg["id"] == cur["id"] and role == cur["audible"]:
                if msg["event"] in ("end", "error"):
                    self.current_speech = None
                self.speech_event.emit(msg["id"], msg["event"], str(msg.get("detail") or ""))
            return
        if msg["type"] == "calibration_update":
            self.update_calibration(Calibration.from_dict(msg["calibration"], base=self.calibration))
        elif msg["type"] == "exit_calibration":
            self.set_calibrating(False)
