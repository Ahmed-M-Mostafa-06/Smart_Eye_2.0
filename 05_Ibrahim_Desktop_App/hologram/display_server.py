"""Display server: serves the display page (HTTP) and drives it live (WebSocket).

* HTTP  (default port 8765) — stdlib ThreadingHTTPServer in a daemon thread,
  read-only, serves only files inside ``hologram/web`` (flat, whitelisted).
* WebSocket (default port 8766) — QWebSocketServer on the Qt event loop.
  A client must send ``hello`` with the pairing token within 5 s, otherwise it
  is disconnected. Every message is validated by :mod:`hologram.protocol`.

Bind to 127.0.0.1 for the in-app preview only, or 0.0.0.0 to let the tablet in.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import shiboken6
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocket, QWebSocketProtocol, QWebSocketServer

from hologram import protocol

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent / "web"
AVATAR_PATH = Path(__file__).resolve().parent.parent / "assets" / "avatar" / "avatar.glb"
AVATAR_SHA256 = "691a53025ec5b8cef3b0a30915e2ffc5002b23f2a958769ccbb0c4b9e69ab898"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
}
HELLO_TIMEOUT_MS = 5000
PING_INTERVAL_MS = 2000
STALE_AFTER_S = 10.0
MAX_CLIENTS = 8


# ------------------------------------------------------------------- HTTP --
class _Handler(BaseHTTPRequestHandler):
    server_version = "SmartEyeDisplay/1"
    ws_port = 0  # set per server class

    def log_message(self, fmt: str, *args: Any) -> None:  # route to logging, not stderr
        log.debug("http %s - " + fmt, self.client_address[0], *args)

    def _send(self, code: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        headers = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff", **(extra or {})}
        for k, v in headers.items():   # a route's own header replaces the default
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        parts = urlsplit(self.path)
        path = parts.path
        if path == "/":
            loc = "/display" + (f"?{parts.query}" if parts.query else "")
            return self._send(302, b"", "text/plain", {"Location": loc})
        if path == "/health":
            body = json.dumps({"ok": True, "app": "SMART EYE 2.0", "protocol": protocol.PROTOCOL_VERSION,
                               "ws_port": self.ws_port}).encode()
            return self._send(200, body, "application/json")
        if path == "/display":
            return self._file("display.html")
        if path.startswith("/static/"):
            return self._file(path[len("/static/"):])
        if path == "/models/avatar.glb":
            return self._model()
        self._send(404, b"Not found", "text/plain")

    def _file(self, name: str) -> None:
        """Serve a file from web/ (sub-folders allowed; no traversal, no hidden parts)."""
        parts = name.split("/")
        if not name or "\\" in name or any(not p or p.startswith(".") for p in parts):
            return self._send(404, b"Not found", "text/plain")
        f = WEB_DIR.joinpath(*parts).resolve()
        if WEB_DIR not in f.parents or not f.is_file() or f.suffix not in MIME:
            return self._send(404, b"Not found", "text/plain")
        self._send(200, f.read_bytes(), MIME[f.suffix])

    def _model(self) -> None:
        """The original avatar.glb, cached by the browser (ETag = its SHA-256)."""
        info = avatar_file_info()
        if not info["exists"]:
            return self._send(404, b"avatar.glb missing - see assets/avatar/README.md", "text/plain")
        etag = f'"{info["sha256"]}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return None
        self._send(200, AVATAR_PATH.read_bytes(), "model/gltf-binary",
                   {"ETag": etag, "Cache-Control": "public, max-age=604800"})


_AVATAR_INFO: dict[str, Any] = {}


def avatar_file_info(path: Path | None = None) -> dict[str, Any]:
    """Existence, size and SHA-256 of the avatar (hashed once per file version)."""
    import hashlib

    f = path or AVATAR_PATH
    if not f.is_file():
        return {"exists": False, "path": str(f), "sha256": None, "matches_original": False, "bytes": 0}
    st = f.stat()
    key = (str(f), st.st_size, st.st_mtime_ns)
    if _AVATAR_INFO.get("key") != key:
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        _AVATAR_INFO.update(key=key, info={"exists": True, "path": str(f), "sha256": h, "bytes": st.st_size,
                                            "matches_original": h == AVATAR_SHA256})
    return dict(_AVATAR_INFO["info"])


# -------------------------------------------------------------- clients --
@dataclass
class ClientInfo:
    client_id: str
    socket: QWebSocket = field(repr=False)
    peer: str
    authed: bool = False
    role: str = "display"
    screen: dict[str, Any] = field(default_factory=dict)
    user_agent: str = ""
    connected_at: float = field(default_factory=time.monotonic)
    last_seen: float = field(default_factory=time.monotonic)
    rtt_ms: float | None = None
    status: dict[str, Any] = field(default_factory=dict)

    avatar: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        return {"client_id": self.client_id, "peer": self.peer, "role": self.role, "screen": self.screen,
                "user_agent": self.user_agent, "rtt_ms": self.rtt_ms, "status": self.status}


class HologramServer(QObject):
    client_joined = Signal(dict)          # summary of an authenticated client
    client_left = Signal(str)             # client_id
    client_updated = Signal(dict)         # status / latency changed
    message = Signal(str, dict)           # (client_id, validated message) — excluding hello/pong
    running_changed = Signal(bool)
    error = Signal(str)

    def __init__(self, token: str) -> None:
        super().__init__()
        self.token = token
        self.host = "127.0.0.1"
        self.http_port = 0
        self.ws_port = 0
        self.clients: dict[str, ClientInfo] = {}
        self._http: ThreadingHTTPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._ws: QWebSocketServer | None = None
        self._snapshot: list[str] = []  # messages every new client receives after welcome
        self._ping = QTimer(self)
        self._ping.timeout.connect(self._tick)

    # ----------------------------------------------------------- lifecycle --
    @property
    def running(self) -> bool:
        return self._ws is not None and self._ws.isListening()

    def start(self, host: str = "127.0.0.1", http_port: int = 8765, ws_port: int = 8766, tries: int = 10) -> bool:
        self.stop()
        self.host = host
        ws = QWebSocketServer("SMART EYE Display", QWebSocketServer.SslMode.NonSecureMode, self)
        addr = QHostAddress(QHostAddress.SpecialAddress.AnyIPv4) if host == "0.0.0.0" else QHostAddress(host)
        for i in range(tries if ws_port else 1):
            if ws.listen(addr, ws_port + i if ws_port else 0):
                break
        else:
            self.error.emit(f"WebSocket port {ws_port} unavailable: {ws.errorString()}")
            ws.deleteLater()
            return False
        self._ws = ws
        self.ws_port = ws.serverPort()
        ws.newConnection.connect(self._on_new_connection)

        handler = type("Handler", (_Handler,), {"ws_port": self.ws_port})
        for i in range(tries if http_port else 1):
            try:
                self._http = ThreadingHTTPServer((host, http_port + i if http_port else 0), handler)
                break
            except OSError as exc:
                last = exc
        else:
            self.error.emit(f"HTTP port {http_port} unavailable: {last}")
            self.stop()
            return False
        self._http.daemon_threads = True
        self.http_port = self._http.server_address[1]
        self._http_thread = threading.Thread(target=self._http.serve_forever, name="hologram-http", daemon=True)
        self._http_thread.start()
        self._ping.start(PING_INTERVAL_MS)
        log.info("Hologram display server on %s http:%d ws:%d", host, self.http_port, self.ws_port)
        self.running_changed.emit(True)
        return True

    def stop(self) -> None:
        was = self.running
        self._ping.stop()
        for c in list(self.clients.values()):
            c.socket.close(QWebSocketProtocol.CloseCode.CloseCodeGoingAway, "server stopping")
        self.clients.clear()
        if self._ws is not None:
            self._ws.close()
            self._ws.deleteLater()
            self._ws = None
        if self._http is not None:
            self._http.shutdown()
            self._http.server_close()
            self._http = None
        if was:
            self.running_changed.emit(False)

    # ------------------------------------------------------------ sending --
    def set_snapshot(self, messages: list[str]) -> None:
        """Messages that describe the current state; sent to every newly paired client."""
        self._snapshot = list(messages)

    def broadcast(self, text: str) -> int:
        n = 0
        for c in self.clients.values():
            if c.authed:
                c.socket.sendTextMessage(text)
                n += 1
        return n

    def send(self, client_id: str, text: str) -> bool:
        c = self.clients.get(client_id)
        if c is None or not c.authed:
            return False
        c.socket.sendTextMessage(text)
        return True

    def displays(self) -> list[ClientInfo]:
        return [c for c in self.clients.values() if c.authed and c.role == "display"]

    # ---------------------------------------------------------- receiving --
    def _on_new_connection(self) -> None:
        while self._ws is not None and self._ws.hasPendingConnections():
            sock = self._ws.nextPendingConnection()
            if len(self.clients) >= MAX_CLIENTS:
                sock.close(QWebSocketProtocol.CloseCode.CloseCodePolicyViolated, "too many clients")
                continue
            cid = uuid.uuid4().hex[:8]
            info = ClientInfo(cid, sock, f"{sock.peerAddress().toString()}:{sock.peerPort()}")
            self.clients[cid] = info
            sock.textMessageReceived.connect(lambda txt, c=cid: self._on_text(c, txt))
            sock.disconnected.connect(lambda c=cid: self._on_disconnected(c))
            QTimer.singleShot(HELLO_TIMEOUT_MS, lambda c=cid: self._enforce_hello(c))

    def _enforce_hello(self, cid: str) -> None:
        c = self.clients.get(cid)
        if c is not None and not c.authed:
            c.socket.close(QWebSocketProtocol.CloseCode.CloseCodePolicyViolated, "no hello")

    def _on_disconnected(self, cid: str) -> None:
        c = self.clients.pop(cid, None)
        if c is not None:
            if shiboken6.isValid(c.socket):
                c.socket.deleteLater()
            if c.authed:
                self.client_left.emit(cid)

    def _on_text(self, cid: str, raw: str) -> None:
        c = self.clients.get(cid)
        if c is None:
            return
        try:
            msg = protocol.decode_client(raw)
        except protocol.ProtocolError as exc:
            log.warning("Bad message from %s: %s", c.peer, exc)
            if not c.authed:
                c.socket.close(QWebSocketProtocol.CloseCode.CloseCodeProtocolError, str(exc)[:100])
            return
        c.last_seen = time.monotonic()
        t = msg["type"]
        if not c.authed:
            if t != "hello" or not secrets.compare_digest(msg["token"], self.token):
                log.warning("Rejected client %s (bad or missing token)", c.peer)
                c.socket.close(QWebSocketProtocol.CloseCode.CloseCodePolicyViolated, "invalid token")
                return
            c.authed = True
            c.role = msg.get("role", "display")
            c.screen = {k: msg.get("screen", {}).get(k) for k in ("w", "h", "dpr")}
            c.user_agent = str(msg.get("ua", ""))[:200]
            c.socket.sendTextMessage(protocol.encode("welcome", client_id=cid, server="SMART EYE 2.0",
                                                     protocol=protocol.PROTOCOL_VERSION))
            for m in self._snapshot:
                c.socket.sendTextMessage(m)
            self.client_joined.emit(c.summary())
            return
        if t == "hello":
            return
        if t == "pong":
            try:
                c.rtt_ms = round((time.monotonic() * 1000) - float(msg.get("t", 0)), 1)
            except (TypeError, ValueError):
                return
            self.client_updated.emit(c.summary())
            return
        if t == "status":
            c.status = {k: msg.get(k) for k in ("fullscreen", "fps", "scene", "visible", "webgl")}
            self.client_updated.emit(c.summary())
            return
        if t == "avatar_status":
            c.avatar = {k: v for k, v in msg.items() if k not in ("v", "type")}
        self.message.emit(cid, msg)

    def role_of(self, client_id: str) -> str | None:
        c = self.clients.get(client_id)
        return c.role if c else None

    def _tick(self) -> None:
        now = time.monotonic()
        ping = protocol.encode("ping", t=round(now * 1000, 1))
        for c in list(self.clients.values()):
            if c.authed and now - c.last_seen > STALE_AFTER_S:
                log.info("Dropping silent client %s", c.peer)
                c.socket.abort()
                continue
            if c.authed:
                c.socket.sendTextMessage(ping)
