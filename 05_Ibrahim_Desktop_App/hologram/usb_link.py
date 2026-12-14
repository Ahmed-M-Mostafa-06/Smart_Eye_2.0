"""USB fallback: forward the display ports to the tablet with ``adb reverse``.

Requires (one-time, on the laptop and the tablet):
  * Android platform-tools (adb) installed — https://developer.android.com/tools/releases/platform-tools
  * Tablet: Developer options -> USB debugging ON, then accept the "Allow USB debugging?" prompt.
After ``adb reverse`` the tablet opens http://localhost:<port>/display — a secure
context, so Chrome can also install the page as a fullscreen app.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class UsbResult:
    ok: bool
    message: str
    steps: list[str] = field(default_factory=list)


def find_adb() -> str | None:
    env = os.getenv("ADB_PATH", "").strip()
    if env and Path(env).exists():
        return env
    found = shutil.which("adb")
    if found:
        return found
    local = os.getenv("LOCALAPPDATA")
    if local:
        cand = Path(local) / "Android" / "Sdk" / "platform-tools" / "adb.exe"
        if cand.exists():
            return str(cand)
    return None


def _run(adb: str, *args: str, timeout: float = 8.0) -> subprocess.CompletedProcess:
    return subprocess.run([adb, *args], capture_output=True, text=True, timeout=timeout, check=False)


def parse_devices(output: str) -> list[tuple[str, str]]:
    """Parse ``adb devices`` output -> [(serial, state)]."""
    rows = []
    for line in output.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2:
            rows.append((parts[0], parts[1]))
    return rows


def setup_reverse(ports: list[int], adb: str | None = None) -> UsbResult:
    adb = adb or find_adb()
    if not adb:
        return UsbResult(False, "adb not found. Install Android platform-tools or set ADB_PATH in .env.",
                         ["adb: not found"])
    steps: list[str] = []
    try:
        dev = _run(adb, "devices")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return UsbResult(False, f"Could not run adb: {exc}", steps)
    devices = parse_devices(dev.stdout)
    steps.append(f"adb devices -> {devices or 'none'}")
    ready = [s for s, st in devices if st == "device"]
    if not devices:
        return UsbResult(False, "No tablet detected over USB. Connect the cable and enable USB debugging.", steps)
    if not ready:
        state = devices[0][1]
        hint = "Unlock the tablet and tap 'Allow' on the USB debugging prompt." if state == "unauthorized" \
            else f"Device state is '{state}'."
        return UsbResult(False, hint, steps)
    serial = ready[0]
    for port in ports:
        r = _run(adb, "-s", serial, "reverse", f"tcp:{port}", f"tcp:{port}")
        steps.append(f"adb reverse tcp:{port} -> {'ok' if r.returncode == 0 else r.stderr.strip()}")
        if r.returncode != 0:
            return UsbResult(False, f"adb reverse failed for port {port}: {r.stderr.strip()}", steps)
    listed = _run(adb, "-s", serial, "reverse", "--list")
    steps.append(f"adb reverse --list -> {listed.stdout.strip() or 'empty'}")
    missing = [p for p in ports if f"tcp:{p}" not in listed.stdout]
    if missing:
        return UsbResult(False, f"Reverse ports not active: {missing}", steps)
    return UsbResult(True, f"USB link ready on {serial}. Open the localhost URL on the tablet.", steps)
