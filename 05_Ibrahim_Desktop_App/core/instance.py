"""One running copy of SMART EYE 2.0 per user, and a safe way to stop it.

* ``InstanceLock``  — an OS file lock on ``<data>/runtime/smart_eye.lock``. The OS releases it
  automatically if the process dies (crash, power cut, Windows restart), so a stale file can
  never block the next start.
* ``smart_eye.pid.json`` — written next to it: PID, process start time, interpreter path and the
  project folder. ``STOP.bat`` uses these to make sure it is talking about *this* app and not
  another Python program that happens to reuse the PID.
* ``ControlServer`` — a ``QLocalServer`` (a named pipe on Windows) that accepts ``ping``,
  ``activate`` and ``shutdown``. ``shutdown`` closes the window the normal way, so speech is
  stopped, the tablet WebSocket is closed and the hologram server is shut down cleanly.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from config.paths import PROJECT_ROOT, AppPaths

log = logging.getLogger(__name__)

APP_ID = "SMART_EYE_2"
PROTOCOL = 1


# ------------------------------------------------------------ identity --
def server_name(paths: AppPaths) -> str:
    """Per-user, per-data-folder name of the control pipe."""
    user = os.getenv("USERNAME") or os.getenv("USER") or "user"
    digest = hashlib.sha1(f"{user}|{paths.root.resolve()}".encode("utf-8")).hexdigest()[:12]
    return f"smarteye2-{digest}"


def _norm(p: str | Path) -> str:
    try:
        return os.path.normcase(str(Path(p).resolve()))
    except OSError:
        return os.path.normcase(str(p))


if sys.platform.startswith("win"):
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _STILL_ACTIVE = 259
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]

    def process_info(pid: int) -> tuple[float, str] | None:
        """(start time as FILETIME ticks, exe path) or None if the process does not exist."""
        h = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return None
        try:
            code = wintypes.DWORD()
            if not _k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != _STILL_ACTIVE:
                return None
            c, e, k, u = (wintypes.FILETIME() for _ in range(4))
            if not _k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
                return None
            start = float((c.dwHighDateTime << 32) | c.dwLowDateTime)
            buf = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buf))
            exe = buf.value if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
            return start, exe
        finally:
            _k32.CloseHandle(h)
else:
    def process_info(pid: int) -> tuple[float, str] | None:
        stat = Path(f"/proc/{int(pid)}/stat")
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
            start = float(fields[19])  # starttime, clock ticks since boot
            exe = os.readlink(f"/proc/{int(pid)}/exe")
            return start, exe
        except (OSError, IndexError, ValueError):
            try:
                os.kill(int(pid), 0)
                return 0.0, ""
            except OSError:
                return None


@dataclass
class PidRecord:
    app: str
    protocol: int
    pid: int
    start_time: float
    exe: str
    project_root: str
    server_name: str
    started_at: str

    @classmethod
    def current(cls, paths: AppPaths) -> "PidRecord":
        info = process_info(os.getpid())
        return cls(APP_ID, PROTOCOL, os.getpid(), info[0] if info else 0.0, info[1] if info else sys.executable,
                   str(PROJECT_ROOT), server_name(paths), time.strftime("%Y-%m-%d %H:%M:%S"))

    @classmethod
    def read(cls, path: Path) -> "PidRecord | None":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("app") != APP_ID:
                return None
            return cls(**{k: data[k] for k in cls.__dataclass_fields__})
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def matches_live_process(self) -> bool:
        """True only if the PID is alive AND is the same process that wrote this record
        (same start time and same interpreter) — protects against PID reuse."""
        info = process_info(self.pid)
        if info is None:
            return False
        start, exe = info
        if self.start_time and start and abs(start - self.start_time) > 1.0:
            return False
        if self.exe and exe and _norm(exe) != _norm(self.exe):
            return False
        return True


# ---------------------------------------------------------------- lock --
class InstanceLock:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self._fh = None
        self._wrote_pid = False

    @property
    def held(self) -> bool:
        return self._fh is not None

    def acquire(self, write_pid: bool = True) -> bool:
        self.paths.runtime.mkdir(parents=True, exist_ok=True)
        fh = open(self.paths.lock_file, "a+b")  # noqa: SIM115 — kept open for the app's lifetime
        try:
            if sys.platform.startswith("win"):
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        self._wrote_pid = write_pid
        if not write_pid:
            return True
        rec = PidRecord.current(self.paths)
        tmp = self.paths.pid_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(rec), indent=2), encoding="utf-8")
        tmp.replace(self.paths.pid_file)
        return True

    def release(self) -> None:
        if self._fh is None:
            return
        rec = PidRecord.read(self.paths.pid_file)
        if getattr(self, "_wrote_pid", False) and rec is not None and rec.pid == os.getpid():
            self.paths.pid_file.unlink(missing_ok=True)
        try:
            if sys.platform.startswith("win"):
                import msvcrt

                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self._fh.close()
        self._fh = None
        if self._wrote_pid:
            try:
                self.paths.lock_file.unlink()
            except OSError:
                pass  # another instance may already hold it again; harmless


def lock_is_free(paths: AppPaths) -> bool:
    """Probe the lock without keeping it (used by STOP to confirm the app has exited)."""
    if not paths.lock_file.exists():
        return True
    probe = InstanceLock(paths)
    try:
        if not probe.acquire(write_pid=False):
            return False
    except OSError:
        return False
    probe.release()
    return True


# ------------------------------------------------------- control pipe --
class ControlServer:
    """Answers ``ping`` / ``activate`` / ``shutdown`` on a local named pipe."""

    def __init__(self, paths: AppPaths, on_activate: Callable[[], None], on_shutdown: Callable[[], None]) -> None:
        from PySide6.QtNetwork import QLocalServer

        self.name = server_name(paths)
        self.on_activate = on_activate
        self.on_shutdown = on_shutdown
        self.server = QLocalServer()
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self.name)  # stale Unix socket after a crash; no-op on Windows
        self.server.newConnection.connect(self._accept)

    def listen(self) -> bool:
        ok = self.server.listen(self.name)
        if not ok:
            log.warning("Control pipe %s not available: %s", self.name, self.server.errorString())
        return ok

    def close(self) -> None:
        self.server.close()

    def _accept(self) -> None:
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(sock.deleteLater)

    def _read(self, sock) -> None:  # noqa: ANN001
        if not sock.canReadLine():
            return
        cmd = bytes(sock.readLine()).decode("utf-8", "replace").strip().lower()
        from PySide6.QtCore import QTimer

        if cmd == "ping":
            reply = f"pong {os.getpid()}"
        elif cmd == "activate":
            reply = "ok"
            QTimer.singleShot(0, self.on_activate)
        elif cmd == "shutdown":
            reply = "ok"
            log.info("Shutdown requested through the control pipe (STOP.bat)")
            QTimer.singleShot(0, self.on_shutdown)
        else:
            reply = "unknown"
        sock.write((reply + "\n").encode("utf-8"))
        sock.flush()
        sock.disconnectFromServer()


def send_command(paths: AppPaths, command: str, timeout_ms: int = 3000) -> str | None:
    """Client side (used by tools/smarteye_ctl.py). Returns the reply or None if nobody answers."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtNetwork import QLocalSocket

    _app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841 — needed for the event loop
    sock = QLocalSocket()
    sock.connectToServer(server_name(paths))
    if not sock.waitForConnected(timeout_ms):
        return None
    sock.write((command + "\n").encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    deadline = time.monotonic() + timeout_ms / 1000
    data = b""
    while b"\n" not in data and time.monotonic() < deadline:
        if sock.waitForReadyRead(200):
            data += bytes(sock.readAll())
        elif sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            break
    sock.abort()
    return data.decode("utf-8", "replace").strip() or None
