"""Calibration of the tablet image for the physical box.

The display page draws content in *design space* — the image exactly as the
viewer should see it (top = image top, left = viewer's left). Calibration then
maps design space onto the tablet screen:

    screen = centre + offset + Rotate(rotation) · Scale(scale·fh, scale·fv) · (design − centre)

with fh = -1 when ``flip_h`` and fv = -1 when ``flip_v``. The JavaScript in
``web/display.js`` applies the *same* order as a CSS transform; ``map_point``
mirrors it so the maths is unit-tested in Python.

Default (from the box geometry): image top at the tablet edge facing the box
BACK and a horizontal mirror, because one 45° reflection reverses left/right.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

from config.paths import app_paths

log = logging.getLogger(__name__)

CALIBRATION_FILE = "hologram_calibration.json"  # inside the per-user data folder (config/paths.py)
ROTATIONS = (0, 90, 180, 270)
LIMITS = {
    "scale": (0.5, 1.5),
    "offset_x_mm": (-40.0, 40.0),
    "offset_y_mm": (-40.0, 40.0),
    "brightness": (0.2, 1.0),
}


@dataclass(frozen=True)
class Calibration:
    rotation: int = 0          # degrees clockwise, one of ROTATIONS
    flip_h: bool = True        # mirror left/right (needed for one reflection)
    flip_v: bool = False
    scale: float = 1.0
    offset_x_mm: float = 0.0   # in virtual-image millimetres (+ = viewer's right)
    offset_y_mm: float = 0.0   # (+ = down in the image)
    brightness: float = 1.0
    show_safe_area: bool = True

    # -------------------------------------------------------------- presets --
    @classmethod
    def top_toward_back(cls) -> "Calibration":
        """Tablet's landscape top edge faces the box back (default mounting)."""
        return cls()

    @classmethod
    def top_toward_front(cls) -> "Calibration":
        """Tablet mounted the other way round (charging port on the other side)."""
        return cls(rotation=180)

    # ----------------------------------------------------------- validation --
    @classmethod
    def from_dict(cls, data: dict[str, Any], base: "Calibration | None" = None) -> "Calibration":
        """Build from untrusted input: unknown keys ignored, values clamped."""
        cur = asdict(base or cls())
        allowed = {f.name for f in fields(cls)}
        for k, v in data.items():
            if k in allowed:
                cur[k] = v
        try:
            rot = int(cur["rotation"]) % 360
        except (TypeError, ValueError):
            rot = 0
        cur["rotation"] = (round(rot / 90) * 90) % 360   # nearest quarter turn on the circle (359 -> 0)
        for key in ("flip_h", "flip_v", "show_safe_area"):
            cur[key] = bool(cur[key])
        for key, (lo, hi) in LIMITS.items():
            try:
                val = float(cur[key])
            except (TypeError, ValueError):
                val = getattr(cls(), key)
            if not math.isfinite(val):
                val = getattr(cls(), key)
            cur[key] = round(min(hi, max(lo, val)), 3)
        return cls(**cur)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def adjusted(self, **changes: Any) -> "Calibration":
        return Calibration.from_dict({**self.to_dict(), **changes})

    # ----------------------------------------------------------------- maths --
    def map_point(self, x: float, y: float, w: float = 2000.0, h: float = 1200.0,
                  px_per_mm: float = 2000.0 / 226.8) -> tuple[float, float]:
        """Design-space pixel (x right, y down) -> tablet-screen pixel."""
        cx, cy = w / 2, h / 2
        fh = -1.0 if self.flip_h else 1.0
        fv = -1.0 if self.flip_v else 1.0
        dx, dy = (x - cx) * self.scale * fh, (y - cy) * self.scale * fv
        a = math.radians(self.rotation)  # clockwise on screen (y points down)
        rx = dx * math.cos(a) - dy * math.sin(a)
        ry = dx * math.sin(a) + dy * math.cos(a)
        return (cx + rx + self.offset_x_mm * px_per_mm, cy + ry + self.offset_y_mm * px_per_mm)


class CalibrationStore:
    """Loads / saves the calibration JSON next to the other config files."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else app_paths().config / CALIBRATION_FILE

    def load(self) -> Calibration:
        if not self.path.exists():
            return Calibration()
        try:
            return Calibration.from_dict(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            log.warning("Ignoring unreadable calibration file %s: %s", self.path, exc)
            return Calibration()

    def save(self, cal: Calibration) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cal.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(self.path)


def with_defaults(cal: Calibration, **kw: Any) -> Calibration:
    return replace(cal, **kw)
