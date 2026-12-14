"""Logging that can never stop the app from starting.

Log files go to the per-user data folder (``%LOCALAPPDATA%\\SMART_EYE_2\\logs`` on Windows),
never into the project folder. If that folder cannot be written either, the app falls back to
the system temp folder, and if even that fails it logs to the console only.
"""

from __future__ import annotations

import logging
import sys
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config.paths import AppPaths, is_writable

LOG_NAME = "smart_eye.log"
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: str, paths: AppPaths) -> Path | None:
    """Configure the root logger. Returns the log file actually used (or None)."""
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # pythonw.exe has no console
        handlers.append(logging.StreamHandler())
    used: Path | None = None
    problems: list[str] = []
    for folder in (paths.logs, Path(tempfile.gettempdir()) / "SMART_EYE_2" / "logs"):
        if not is_writable(folder):
            problems.append(f"{folder} is not writable")
            continue
        try:
            fh = RotatingFileHandler(folder / LOG_NAME, maxBytes=2_000_000, backupCount=5, encoding="utf-8",
                                     delay=False)
        except OSError as exc:
            problems.append(f"{folder}: {exc}")
            continue
        handlers.append(fh)
        used = folder / LOG_NAME
        break
    if not handlers:
        handlers.append(logging.NullHandler())
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
        h.close()
    logging.basicConfig(level=getattr(logging, level, logging.INFO), format=FORMAT, handlers=handlers, force=True)
    for p in problems:
        logging.getLogger(__name__).warning("Log folder skipped: %s", p)
    if used is None:
        logging.getLogger(__name__).warning("No writable log folder; logging to the console only.")
    return used
