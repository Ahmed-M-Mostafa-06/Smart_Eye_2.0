"""Start / stop / check SMART EYE 2.0 safely. Used by START.bat, STOP.bat and CHECK_SYSTEM.bat.

    python tools/smarteye_ctl.py start [--console] [--timeout 90]
    python tools/smarteye_ctl.py stop  [--timeout 25] [--force]
    python tools/smarteye_ctl.py status
    python tools/smarteye_ctl.py check

Exit codes: 0 ok · 1 failed · 2 already running (start) / not running (stop) · 3 needs --force · 4 refused
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import _load_dotenv  # noqa: E402

_load_dotenv()  # .env may set SMART_EYE_DATA_DIR / ports; secrets are never printed
from config.paths import PROJECT_ROOT, app_paths, is_writable  # noqa: E402
from core.instance import PidRecord, lock_is_free, process_info, send_command  # noqa: E402

OK, FAILED, NOOP, NEEDS_FORCE, REFUSED = 0, 1, 2, 3, 4


def say(msg: str) -> None:
    print(msg, flush=True)


def _tail(path: Path, n: int = 25) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-n:])


def _same_root(rec: PidRecord) -> bool:
    try:
        return os.path.normcase(str(Path(rec.project_root).resolve())) == os.path.normcase(str(PROJECT_ROOT))
    except OSError:
        return False


def _gui_python() -> str:
    """pythonw.exe next to python.exe on Windows (no extra console window), else the same python."""
    exe = Path(sys.executable)
    if sys.platform.startswith("win"):
        w = exe.with_name("pythonw.exe")
        if w.exists():
            return str(w)
    return str(exe)


def _cleanup_stale() -> list[str]:
    """Remove PID / lock files only after confirming no process holds the lock."""
    paths = app_paths()
    removed = []
    if lock_is_free(paths):
        for f in (paths.pid_file, paths.lock_file):
            if f.exists():
                try:
                    f.unlink()
                    removed.append(f.name)
                except OSError:
                    pass
    return removed


# ------------------------------------------------------------------ status --
def status() -> tuple[str, PidRecord | None, str | None]:
    """('running' | 'unresponsive' | 'stopped', record, ping reply)."""
    paths = app_paths()
    reply = send_command(paths, "ping", 1500)
    rec = PidRecord.read(paths.pid_file)
    if reply and reply.startswith("pong"):
        return "running", rec, reply
    if rec is not None and rec.matches_live_process() and not lock_is_free(paths):
        return "unresponsive", rec, None
    return "stopped", rec, None


def cmd_status(_a: argparse.Namespace) -> int:
    st, rec, _ = status()
    if st == "stopped":
        say("SMART EYE 2.0 is not running.")
        return NOOP
    say(f"SMART EYE 2.0 is {st}: PID {rec.pid if rec else '?'}, started {rec.started_at if rec else '?'}, "
        f"from {rec.project_root if rec else '?'}")
    return OK


# ------------------------------------------------------------------- start --
def cmd_start(a: argparse.Namespace) -> int:
    paths = app_paths()
    for d in (paths.root, paths.logs, paths.runtime):
        if not is_writable(d):
            say(f"[ERROR] Cannot write to {d}\n        Check the folder permissions or set SMART_EYE_DATA_DIR in .env.")
            return FAILED
    paths.ensure()

    st, rec, _ = status()
    if st == "running":
        send_command(paths, "activate", 1500)
        say(f"[INFO] SMART EYE 2.0 is already running (PID {rec.pid if rec else '?'}). "
            "Its window was brought to the front - no second copy was started.")
        return NOOP
    if st == "unresponsive":
        say(f"[WARN] SMART EYE 2.0 (PID {rec.pid}) is still running but does not answer.\n"
            "       Run STOP.bat first, then START.bat again.")
        return NOOP
    removed = _cleanup_stale()
    if removed:
        say(f"[INFO] Removed leftover runtime files from a previous run: {', '.join(removed)}")

    out_path = paths.logs / "startup_output.log"
    env = dict(os.environ, SMART_EYE_LAUNCHED_BY="START.bat", PYTHONUNBUFFERED="1")
    cmd = [str(sys.executable) if a.console else _gui_python(), str(PROJECT_ROOT / "main.py")]
    kwargs: dict = {"cwd": str(PROJECT_ROOT), "env": env, "stdin": subprocess.DEVNULL}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                                   if not a.console else 0)
    else:
        kwargs["start_new_session"] = True
    say("[....] Starting SMART EYE 2.0 ...")
    with open(out_path, "w", encoding="utf-8") as out:
        kwargs.update(stdout=out, stderr=subprocess.STDOUT)
        proc = subprocess.Popen(cmd, **kwargs)  # noqa: S603 — fixed interpreter + project main.py

    deadline = time.monotonic() + a.timeout
    while time.monotonic() < deadline:
        code = proc.poll()
        if code is not None:
            if code == 3:
                say("[INFO] Another copy of SMART EYE 2.0 was already running; its window was brought to the front.")
                return NOOP
            say(f"[ERROR] SMART EYE 2.0 closed during startup (exit code {code}).")
            say("------ program output ------")
            say(_tail(out_path, 40) or "(empty)")
            say(f"------ last log lines ({paths.logs / 'smart_eye.log'}) ------")
            say(_tail(paths.logs / "smart_eye.log", 15) or "(empty)")
            return FAILED
        reply = send_command(paths, "ping", 800)
        if reply and reply.startswith("pong"):
            say(f"[ OK ] SMART EYE 2.0 is running (PID {reply.split()[-1]}).")
            say(f"       Logs: {paths.logs}")
            say("       Use STOP.bat to close it safely.")
            return OK
        time.sleep(0.5)
    say(f"[WARN] SMART EYE 2.0 started but did not report ready within {a.timeout:.0f} s.")
    say(f"       Check the window and the log: {paths.logs / 'smart_eye.log'}")
    return FAILED


# -------------------------------------------------------------------- stop --
def _wait_exit(pid: int, timeout: float) -> bool:
    paths = app_paths()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process_info(pid) is None or lock_is_free(paths):
            # lock_is_free can only be True after the app released it on exit
            time.sleep(0.3)
            if process_info(pid) is None or lock_is_free(paths):
                return True
        time.sleep(0.4)
    return False


def cmd_stop(a: argparse.Namespace) -> int:
    paths = app_paths()
    st, rec, reply = status()
    if st == "stopped":
        removed = _cleanup_stale()
        say("[INFO] SMART EYE 2.0 is not running." + (f" Cleaned up: {', '.join(removed)}" if removed else ""))
        return NOOP
    if rec is None:
        say("[ERROR] The app answers but its PID file is missing; not stopping anything blindly.")
        return REFUSED
    if reply and reply.split()[-1] != str(rec.pid):
        say(f"[ERROR] PID mismatch (pipe says {reply.split()[-1]}, PID file says {rec.pid}); refusing to stop.")
        return REFUSED
    if not rec.matches_live_process():
        say(f"[ERROR] PID {rec.pid} is not the SMART EYE 2.0 process that wrote the PID file; refusing.")
        return REFUSED
    if not _same_root(rec):
        say(f"[ERROR] The running SMART EYE 2.0 belongs to another copy: {rec.project_root}\n"
            f"        Use the STOP.bat inside that folder.")
        return REFUSED

    say(f"[....] Asking SMART EYE 2.0 (PID {rec.pid}) to close: stop speech, close the tablet link, "
        "stop the hologram server, save settings ...")
    if st == "running" and send_command(paths, "shutdown", 3000) == "ok" and _wait_exit(rec.pid, a.timeout):
        removed = _cleanup_stale()
        say("[ OK ] SMART EYE 2.0 closed normally." + (f" Removed: {', '.join(removed)}" if removed else ""))
        return OK

    if not a.force:
        say(f"[WARN] SMART EYE 2.0 (PID {rec.pid}) did not close within {a.timeout:.0f} s.")
        return NEEDS_FORCE
    if not rec.matches_live_process():  # re-check right before terminating
        _cleanup_stale()
        say("[ OK ] The process exited.")
        return OK
    say(f"[WARN] Ending PID {rec.pid} ({rec.exe}) - only this SMART EYE 2.0 process.")
    try:
        if sys.platform.startswith("win"):
            subprocess.run(["taskkill", "/PID", str(rec.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            import signal

            os.kill(rec.pid, signal.SIGKILL)
    except OSError as exc:
        say(f"[ERROR] Could not end PID {rec.pid}: {exc}")
        return FAILED
    if _wait_exit(rec.pid, 10):
        _cleanup_stale()
        say("[ OK ] SMART EYE 2.0 was ended. Calibration and voice settings were already saved when changed.")
        return OK
    say(f"[ERROR] PID {rec.pid} is still running.")
    return FAILED


# ------------------------------------------------------------------- check --
def cmd_check(_a: argparse.Namespace) -> int:
    from tools.check_system import main as check_main

    return check_main([])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--timeout", type=float, default=90.0)
    s.add_argument("--console", action="store_true", help="run with python.exe and keep output (debugging)")
    s.set_defaults(fn=cmd_start)
    t = sub.add_parser("stop")
    t.add_argument("--timeout", type=float, default=25.0)
    t.add_argument("--force", action="store_true", help="end the verified SMART EYE process if it hangs")
    t.set_defaults(fn=cmd_stop)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
