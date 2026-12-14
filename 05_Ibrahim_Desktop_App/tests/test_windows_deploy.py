"""Windows deployment: writable-data paths, logging, single instance, START/STOP control.

The end-to-end tests launch the real app (main.py) in a separate process through
tools/smarteye_ctl.py — the same code START.bat and STOP.bat run.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CTL = ROOT / "tools" / "smarteye_ctl.py"


# ------------------------------------------------------------------ paths --
def test_data_root_windows_default(monkeypatch, tmp_path):
    from config import paths

    monkeypatch.delenv("SMART_EYE_DATA_DIR", raising=False)
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert paths.default_data_root() == tmp_path / "Local" / "SMART_EYE_2"


def test_data_root_override_and_layout(monkeypatch, tmp_path):
    from config.paths import PROJECT_ROOT, app_paths

    monkeypatch.setenv("SMART_EYE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("SMART_EYE_CONFIG_DIR", raising=False)
    p = app_paths().ensure()
    for d in (p.logs, p.cache, p.tmp, p.runtime, p.config, p.sessions, p.reports):
        assert d.is_dir() and tmp_path in d.parents
        assert PROJECT_ROOT not in d.parents


def test_settings_writable_dirs_never_in_project(monkeypatch, tmp_path):
    from config.paths import PROJECT_ROOT
    from config.settings import load_settings

    monkeypatch.setenv("SMART_EYE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SESSIONS_DIR", "sessions")  # the old .env value
    monkeypatch.setenv("REPORTS_DIR", "")
    s = load_settings()
    assert s.sessions_dir == tmp_path / "sessions"
    assert s.reports_dir == tmp_path / "reports_out"
    assert PROJECT_ROOT not in s.sessions_dir.parents


def test_no_drive_letters_in_code():
    """No path in the code depends on F: or C:."""
    import re

    pat = re.compile(r"""["'][A-Za-z]:\\""")
    offenders = []
    for f in list(ROOT.glob("*.py")) + [p for d in ("config", "core", "gui", "hologram", "integration")
                                        for p in (ROOT / d).rglob("*.py")]:
        if pat.search(f.read_text(encoding="utf-8")):
            offenders.append(str(f.relative_to(ROOT)))
    assert offenders == []


def test_hologram_settings_default_to_data_folder(monkeypatch, tmp_path):
    from hologram.calibration import CalibrationStore
    from hologram.link import load_or_create_token

    monkeypatch.setenv("SMART_EYE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SMART_EYE_CONFIG_DIR", raising=False)
    assert CalibrationStore().path == tmp_path / "config" / "hologram_calibration.json"
    load_or_create_token()
    assert (tmp_path / "config" / "hologram_pairing.json").exists()


def test_migrate_legacy_config_copies_once(monkeypatch, tmp_path):
    from config.paths import app_paths, migrate_legacy_config

    legacy = tmp_path / "old_config"
    legacy.mkdir()
    (legacy / "hologram_calibration.json").write_text('{"scale": 1.1}')
    (legacy / "hologram_pairing.json").write_text('{"token": "keepthistoken"}')
    monkeypatch.setenv("SMART_EYE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("SMART_EYE_CONFIG_DIR", raising=False)
    p = app_paths().ensure()
    assert sorted(migrate_legacy_config(p, legacy)) == ["hologram_calibration.json", "hologram_pairing.json"]
    assert json.loads((p.config / "hologram_pairing.json").read_text())["token"] == "keepthistoken"
    (p.config / "hologram_calibration.json").write_text('{"scale": 0.9}')  # changed later on the tablet
    assert migrate_legacy_config(p, legacy) == []  # never overwrites
    assert json.loads((p.config / "hologram_calibration.json").read_text())["scale"] == 0.9
    assert (legacy / "hologram_pairing.json").exists()  # originals untouched


def test_logging_falls_back_when_data_folder_is_not_writable(monkeypatch, tmp_path):
    import logging

    from config.paths import AppPaths
    from core.logging_setup import setup_logging

    blocker = tmp_path / "data"
    blocker.write_text("a file where the folder should be")  # mkdir -> error, like WinError 5
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path / "tmp"))
    used = setup_logging("INFO", AppPaths(blocker))
    assert used is not None and used.parent == tmp_path / "tmp" / "SMART_EYE_2" / "logs"
    logging.getLogger("t").info("hello")
    assert "hello" in used.read_text(encoding="utf-8")
    logging.shutdown()


def test_demo_image_goes_to_cache_if_missing(monkeypatch, tmp_path):
    from integration import mock_service

    monkeypatch.setenv("SMART_EYE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(mock_service, "DEMO_IMAGE_PATH", tmp_path / "missing" / "demo_fundus_synthetic.png")
    out = mock_service.ensure_demo_image()
    assert out == tmp_path / "cache" / "demo_fundus_synthetic.png" and out.exists()
    assert not (tmp_path / "missing").exists()


# ------------------------------------------------------------ instance --
def test_instance_lock_is_exclusive_and_released(tmp_path):
    from config.paths import AppPaths
    from core.instance import InstanceLock, PidRecord, lock_is_free

    p = AppPaths(tmp_path)
    a, b = InstanceLock(p), InstanceLock(p)
    assert a.acquire()
    assert not b.acquire()
    rec = PidRecord.read(p.pid_file)
    assert rec and rec.pid == os.getpid() and rec.matches_live_process()
    a.release()
    assert not p.pid_file.exists()
    assert lock_is_free(p)


def test_pid_record_rejects_reused_pid(tmp_path):
    from core.instance import PidRecord

    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        time.sleep(0.3)
        rec = PidRecord("SMART_EYE_2", 1, other.pid, 12345.0, sys.executable, str(ROOT), "x", "now")
        assert not rec.matches_live_process()  # same PID, different start time -> not ours
    finally:
        other.kill()
        other.wait()


# ------------------------------------------------------ end-to-end app --
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app_env(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    env.update(SMART_EYE_DATA_DIR=str(tmp_path / "LocalAppData" / "SMART_EYE_2"),
               QT_QPA_PLATFORM="offscreen", SMART_EYE_SOFTWARE_GL="1",
               HOLOGRAM_HTTP_PORT=str(_free_port()), HOLOGRAM_WS_PORT=str(_free_port()))
    env.pop("SMART_EYE_CONFIG_DIR", None)
    yield env
    subprocess.run([sys.executable, str(CTL), "stop", "--force", "--timeout", "10"], env=env,
                   capture_output=True, timeout=60)


def ctl(env, *args, timeout=150):
    r = subprocess.run([sys.executable, str(CTL), *args], env=env, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def _project_snapshot() -> set[str]:
    skip = {".git", "__pycache__", ".pytest_cache"}
    return {str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if not (set(p.relative_to(ROOT).parts) & skip)}


def _health(env) -> dict:
    with urllib.request.urlopen(f"http://127.0.0.1:{env['HOLOGRAM_HTTP_PORT']}/health", timeout=5) as r:
        return json.loads(r.read())


def test_start_stop_restart_duplicate_and_other_python_untouched(app_env):
    data = Path(app_env["SMART_EYE_DATA_DIR"])
    before = _project_snapshot()
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])  # "another Python app"
    try:
        # 1. start
        rc, out = ctl(app_env, "start")
        assert rc == 0, out
        rec = json.loads((data / "runtime" / "smart_eye.pid.json").read_text())
        assert rec["app"] == "SMART_EYE_2" and Path(rec["project_root"]) == ROOT
        # hologram server (H1) is up inside the app
        assert _health(app_env)["app"] == "SMART EYE 2.0"

        # 4. second start (double click by mistake) -> refused, same PID still running
        rc, out = ctl(app_env, "start")
        assert rc == 2 and "already running" in out, out
        # running main.py directly a second time is refused too
        r = subprocess.run([sys.executable, str(ROOT / "main.py")], env=app_env, capture_output=True, text=True,
                           timeout=120)
        assert r.returncode == 3, r.stdout + r.stderr
        assert json.loads((data / "runtime" / "smart_eye.pid.json").read_text())["pid"] == rec["pid"]

        # 2. graceful stop
        rc, out = ctl(app_env, "stop")
        assert rc == 0 and "closed normally" in out, out
        assert not (data / "runtime" / "smart_eye.pid.json").exists()
        log = (data / "logs" / "smart_eye.log").read_text(encoding="utf-8")
        assert "Graceful shutdown" in log and "stopped (exit code 0)" in log
        assert "PermissionError" not in log and "Traceback" not in log
        with pytest.raises(OSError):
            _health(app_env)  # server closed, port released

        # 9. the other Python program is still alive
        assert bystander.poll() is None

        # 3. restart after closing
        rc, out = ctl(app_env, "start")
        assert rc == 0, out
        assert _health(app_env)["ok"] is True
        rc, out = ctl(app_env, "stop")
        assert rc == 0, out
        rc, out = ctl(app_env, "stop")
        assert rc == 2 and "not running" in out
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()
    # 6. nothing was written into the project folder
    assert _project_snapshot() == before
    assert (data / "config" / "hologram_pairing.json").exists()


def test_recovers_after_crash_or_windows_restart(app_env):
    """Power cut / restart: the process is gone but runtime files remain. START must still work."""
    data = Path(app_env["SMART_EYE_DATA_DIR"])
    rc, out = ctl(app_env, "start")
    assert rc == 0, out
    pid = json.loads((data / "runtime" / "smart_eye.pid.json").read_text())["pid"]
    from core.instance import process_info

    os.kill(pid, 9)  # no clean-up at all (TerminateProcess on Windows)
    for _ in range(100):
        if process_info(pid) is None:
            break
        time.sleep(0.1)
    assert (data / "runtime" / "smart_eye.pid.json").exists()  # stale file left behind
    rc, out = ctl(app_env, "status")
    assert rc == 2
    rc, out = ctl(app_env, "start")
    assert rc == 0 and "leftover" in out, out
    rc, out = ctl(app_env, "stop")
    assert rc == 0, out


def test_stop_refuses_a_foreign_process(app_env):
    """A PID file that points at some other Python program must never get it stopped."""
    data = Path(app_env["SMART_EYE_DATA_DIR"])
    (data / "runtime").mkdir(parents=True, exist_ok=True)
    victim = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    try:
        time.sleep(0.3)
        fake = {"app": "SMART_EYE_2", "protocol": 1, "pid": victim.pid, "start_time": 1.0,
                "exe": sys.executable, "project_root": str(ROOT), "server_name": "x", "started_at": "now"}
        (data / "runtime" / "smart_eye.pid.json").write_text(json.dumps(fake))
        rc, out = ctl(app_env, "stop", "--force", "--timeout", "3")
        assert rc == 2, out  # "not running" — the record does not match the live process
        assert victim.poll() is None
    finally:
        victim.kill()
        victim.wait()


def test_stop_refuses_app_from_another_copy(app_env, tmp_path):
    """A SMART EYE started from F:\\ is not stopped by the STOP.bat in C:\\ (and vice versa)."""
    data = Path(app_env["SMART_EYE_DATA_DIR"])
    rc, out = ctl(app_env, "start")
    assert rc == 0, out
    pid_file = data / "runtime" / "smart_eye.pid.json"
    rec = json.loads(pid_file.read_text())
    rec["project_root"] = str(tmp_path / "other_copy")
    pid_file.write_text(json.dumps(rec))
    rc, out = ctl(app_env, "stop")
    assert rc == 4 and "another copy" in out, out
    rec["project_root"] = str(ROOT)
    pid_file.write_text(json.dumps(rec))
    rc, out = ctl(app_env, "stop")
    assert rc == 0, out


def test_check_system_quick_passes():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_system.py"), "--quick"],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "GEMINI_API_KEY=" not in r.stdout


def test_batch_files_present_and_safe():
    for name in ("SETUP.bat", "START.bat", "STOP.bat", "CHECK_SYSTEM.bat", "tools/windows/_env.bat",
                 "tools/windows/RUN_TESTS.bat", "tools/windows/TEST_GEMINI.bat",
                 "tools/windows/DIAGNOSE_GEMINI.bat"):
        raw = (ROOT / name).read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), f"{name} needs CRLF line endings"
        text = raw.decode("ascii")
        assert "/IM python" not in text.replace("  ", " ") and "taskkill /im" not in text.lower()
        assert "GEMINI_API_KEY=" not in text
