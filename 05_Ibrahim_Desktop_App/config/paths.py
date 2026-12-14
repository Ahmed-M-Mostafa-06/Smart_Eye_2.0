"""Where SMART EYE 2.0 keeps its files.

Two kinds of files:

* **Project files** (code, fonts, images, the avatar model, ``model_contract.json``) stay inside
  the project folder (``PROJECT_ROOT``). The app only reads them.
* **Writable data** (logs, cache, temporary files, runtime lock, sessions, generated reports and
  the settings that change while the app runs, such as hologram calibration, pairing token and
  voice) lives in a per-user data folder:

  =========  =============================================
  Windows    ``%LOCALAPPDATA%\\SMART_EYE_2``
  macOS      ``~/Library/Application Support/SMART_EYE_2``
  Linux      ``$XDG_DATA_HOME/SMART_EYE_2`` (``~/.local/share/SMART_EYE_2``)
  =========  =============================================

  ``SMART_EYE_DATA_DIR`` overrides it (tests and portable installs use this).

No drive letters are hard-coded anywhere: the project may live on ``C:``, ``F:`` or a USB stick.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_DIR_NAME = "SMART_EYE_2"

# Settings files that used to live in PROJECT_ROOT/config and are written while the app runs.
MUTABLE_CONFIG_FILES = ("hologram_calibration.json", "hologram_pairing.json", "hologram_voice.json")


def default_data_root() -> Path:
    env = os.getenv("SMART_EYE_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    if sys.platform.startswith("win"):
        base = os.getenv("LOCALAPPDATA", "").strip()
        return (Path(base) if base else Path.home() / "AppData" / "Local") / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    xdg = os.getenv("XDG_DATA_HOME", "").strip()
    return (Path(xdg) if xdg else Path.home() / ".local" / "share") / APP_DIR_NAME


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    @property
    def runtime(self) -> Path:
        return self.root / "runtime"

    @property
    def config(self) -> Path:
        """Settings written while the app runs (calibration, pairing token, voice)."""
        env = os.getenv("SMART_EYE_CONFIG_DIR", "").strip()
        return Path(env) if env else self.root / "config"

    @property
    def sessions(self) -> Path:
        return self.root / "sessions"

    @property
    def reports(self) -> Path:
        return self.root / "reports_out"

    @property
    def lock_file(self) -> Path:
        return self.runtime / "smart_eye.lock"

    @property
    def pid_file(self) -> Path:
        return self.runtime / "smart_eye.pid.json"

    def resolve(self, value: str, default: Path) -> Path:
        """Relative paths from .env (e.g. ``SESSIONS_DIR=sessions``) are placed in the data folder."""
        value = (value or "").strip()
        if not value:
            return default
        p = Path(value).expanduser()
        return p if p.is_absolute() else self.root / p

    def ensure(self) -> "AppPaths":
        for d in (self.logs, self.cache, self.tmp, self.runtime, self.config, self.sessions, self.reports):
            d.mkdir(parents=True, exist_ok=True)
        return self


def app_paths() -> AppPaths:
    """Read the environment every time so tests (and .env) can change the location."""
    return AppPaths(default_data_root())


def is_writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".write_test_", delete=True):
            pass
        return True
    except OSError:
        return False


def migrate_legacy_config(paths: AppPaths, legacy_dir: Path = PROJECT_ROOT / "config") -> list[str]:
    """Copy calibration / pairing / voice saved by older versions inside the project folder.

    Copy only (never move or delete) and only when the new file does not exist yet, so the
    calibration the user already did on the box and the paired tablet keep working.
    """
    copied: list[str] = []
    try:
        if legacy_dir.resolve() == paths.config.resolve():
            return copied
    except OSError:
        return copied
    for name in MUTABLE_CONFIG_FILES:
        src, dst = legacy_dir / name, paths.config / name
        if src.is_file() and not dst.exists():
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                copied.append(name)
            except OSError:
                pass
    return copied
