"""2D-painted hologram preview (Phase 2).

Renders the four scenes on black with cyan holographic styling and supports
the three output modes (desktop, mirrored, 4-view Pepper's Ghost pyramid).
Phase 6 replaces the drawing with Qt Quick 3D but keeps this interface:
``set_scene``, ``set_mode``, ``set_data``, ``set_assistant_state``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

CYAN = QColor("#22D3EE")
TEAL = QColor("#2DD4BF")
AMBER = QColor("#F5B544")
VIOLET = QColor("#A78BFA")
RED = QColor("#F87171")

SCENES = ("retina", "analysis", "results", "assistant")
MODES = ("desktop", "mirrored", "pyramid")


def _c(color: QColor, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


@dataclass
class HoloData:
    scores: list[tuple[str, float]] | None = None  # (code, score) from the session
    is_mock: bool = False
    assistant_state: str = "idle"
    analyzing: bool = False


class HoloRenderer:
    def __init__(self) -> None:
        self.scene = "retina"
        self.mode = "desktop"
        self.data = HoloData()
        self.speed = 1.0
        rnd = random.Random(3)
        self._particles = [(rnd.random(), rnd.random(), rnd.uniform(0.3, 1.0)) for _ in range(90)]
        self._vessels = []
        for _ in range(9):
            ang = rnd.uniform(0, 2 * math.pi)
            pts, la, lo = [], 0.15 * math.cos(ang), 0.15 * math.sin(ang)
            for _ in range(18):
                ang += rnd.gauss(0, 0.25)
                la += 0.07 * math.cos(ang)
                lo += 0.07 * math.sin(ang)
                pts.append((la, lo))
            self._vessels.append(pts)

    # ---------------------------------------------------------------- api --
    def paint(self, p: QPainter, rect: QRectF, t: float) -> None:
        p.fillRect(rect, QColor("#000000"))
        if self.mode == "pyramid":
            s = min(rect.width(), rect.height())
            cell = s / 3
            c = rect.center()
            for i, (dx, dy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
                p.save()
                p.translate(c.x() + dx * cell, c.y() + dy * cell)
                p.rotate(180 + 90 * i)  # each face points to the pyramid centre
                self._scene(p, QRectF(-cell / 2, -cell / 2, cell, cell), t, small=True)
                p.restore()
            p.setPen(QPen(_c(CYAN, 0.18), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(c.x() - s / 2, c.y() - s / 2), QPointF(c.x() + s / 2, c.y() + s / 2))
            p.drawLine(QPointF(c.x() + s / 2, c.y() - s / 2), QPointF(c.x() - s / 2, c.y() + s / 2))
        elif self.mode == "mirrored":
            p.save()
            p.translate(rect.center().x() * 2, 0)
            p.scale(-1, 1)
            self._scene(p, rect, t)
            p.restore()
        else:
            self._scene(p, rect, t)

    # -------------------------------------------------------------- scenes --
    def _scene(self, p: QPainter, r: QRectF, t: float, small: bool = False) -> None:
        t *= self.speed
        {"retina": self._retina, "analysis": self._analysis, "results": self._results,
         "assistant": self._assistant}[self.scene](p, r, t, small)
        if self.data.is_mock and self.scene in ("results", "analysis"):
            p.setPen(_c(AMBER, 0.9))
            p.setFont(QFont("Inter", max(7, int(r.height() * 0.028)), QFont.Weight.Bold))
            p.drawText(r.adjusted(10, 8, -10, -8), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
                       "MOCK DATA")

    def _sphere(self, p: QPainter, c: QPointF, R: float, rot: float, tilt: float = 0.35,
                alpha: float = 1.0) -> None:
        def proj(lat: float, lon: float) -> tuple[QPointF, float]:
            x = math.cos(lat) * math.sin(lon + rot)
            y = math.sin(lat)
            z = math.cos(lat) * math.cos(lon + rot)
            y2 = y * math.cos(tilt) - z * math.sin(tilt)
            z2 = y * math.sin(tilt) + z * math.cos(tilt)
            return QPointF(c.x() + R * x, c.y() - R * y2), z2

        glow = QRadialGradient(c, R * 1.5)
        glow.setColorAt(0, _c(CYAN, 0.18 * alpha))
        glow.setColorAt(1, _c(CYAN, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(c, R * 1.5, R * 1.5)
        for k in range(-5, 6):  # latitude lines
            lat = k * math.pi / 12
            prev = None
            for i in range(49):
                q, z = proj(lat, i * 2 * math.pi / 48)
                if prev:
                    p.setPen(QPen(_c(CYAN, (0.12 + 0.5 * max(0, z)) * alpha), 1))
                    p.drawLine(prev, q)
                prev = q
        for k in range(12):  # meridians
            lon = k * math.pi / 6
            prev = None
            for i in range(25):
                q, z = proj(-math.pi / 2 + i * math.pi / 24, lon)
                if prev:
                    p.setPen(QPen(_c(CYAN, (0.10 + 0.45 * max(0, z)) * alpha), 1))
                    p.drawLine(prev, q)
                prev = q
        # iris on the front (lon = 0)
        pts = [proj(0.32 * math.sin(a), 0.32 * math.cos(a)) for a in [i * 2 * math.pi / 36 for i in range(37)]]
        path = QPainterPath(pts[0][0])
        for q, _ in pts[1:]:
            path.lineTo(q)
        front = proj(0, 0)[1]
        p.setPen(QPen(_c(TEAL, (0.3 + 0.6 * max(0, front)) * alpha), 2))
        p.setBrush(_c(TEAL, 0.10 * max(0, front) * alpha))
        p.drawPath(path)
        # retinal vessels on the back hemisphere (lon = pi)
        for v in self._vessels:
            prev = None
            for la, lo in v:
                q, z = proj(la, math.pi + lo)
                if prev:
                    p.setPen(QPen(_c(RED, (0.15 + 0.55 * max(0, z)) * alpha), 1.6))
                    p.drawLine(prev, q)
                prev = q

    def _retina(self, p: QPainter, r: QRectF, t: float, small: bool) -> None:
        c = r.center()
        R = min(r.width(), r.height()) * 0.30
        self._sphere(p, c, R, t * 0.6)
        self._title(p, r, "RETINA", "3D eye model · fundus map", small)

    def _analysis(self, p: QPainter, r: QRectF, t: float, small: bool) -> None:
        c = r.center()
        R = min(r.width(), r.height()) * 0.28
        self._sphere(p, c, R, t * 0.9, alpha=0.75)
        # scanning beam
        y = c.y() + R * 1.1 * math.sin(t * 2.2)
        g = QLinearGradient(QPointF(0, y - 14), QPointF(0, y + 14))
        g.setColorAt(0, _c(CYAN, 0))
        g.setColorAt(0.5, _c(CYAN, 0.55))
        g.setColorAt(1, _c(CYAN, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRect(QRectF(c.x() - R * 1.4, y - 14, R * 2.8, 28))
        p.setPen(QPen(_c(QColor("#E6FBFF"), 0.9), 1.5))
        p.drawLine(QPointF(c.x() - R * 1.4, y), QPointF(c.x() + R * 1.4, y))
        # particles flowing to the core
        p.setPen(Qt.PenStyle.NoPen)
        for px, py, sp in self._particles:
            ph = (py + t * 0.25 * sp) % 1.0
            ang = px * 2 * math.pi + t * 0.2
            rad = R * (2.0 - 1.6 * ph)
            q = QPointF(c.x() + rad * math.cos(ang), c.y() + rad * math.sin(ang) * 0.6)
            p.setBrush(_c(TEAL, 0.25 + 0.6 * ph))
            p.drawEllipse(q, 1.6 + 1.2 * ph, 1.6 + 1.2 * ph)
        # horizontal scanlines
        p.setPen(QPen(_c(CYAN, 0.05), 1))
        step = 4
        yy = r.top()
        while yy < r.bottom():
            p.drawLine(QPointF(r.left(), yy), QPointF(r.right(), yy))
            yy += step
        dots = "." * (int(t * 2) % 4)
        self._title(p, r, "ANALYSIS", f"processing{dots}" if self.data.analyzing else "scanning preview", small)

    def _results(self, p: QPainter, r: QRectF, t: float, small: bool) -> None:
        scores = self.data.scores
        if not scores:
            self._title(p, r, "RESULTS", "no analysis results in this session", small)
            p.setPen(_c(CYAN, 0.5))
            p.setFont(QFont("Inter", max(7, int(r.height() * 0.035))))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "Run an analysis to populate this scene")
            return
        n = len(scores)
        base_y = r.top() + r.height() * 0.78
        span = r.width() * 0.76
        x0 = r.center().x() - span / 2
        bw = span / n * 0.55
        maxh = r.height() * 0.48
        top = max(s for _, s in scores)
        depth = bw * 0.45
        for i, (code, s) in enumerate(scores):
            grow = min(1.0, t * 0.8)  # animate in
            h = maxh * s * grow * (1 + 0.02 * math.sin(t * 2 + i))
            x = x0 + i * span / n + (span / n - bw) / 2
            col = AMBER if self.data.is_mock else (TEAL if s == top else CYAN)
            front = QRectF(x, base_y - h, bw, h)
            g = QLinearGradient(front.topLeft(), front.bottomLeft())
            g.setColorAt(0, _c(col, 0.85))
            g.setColorAt(1, _c(col, 0.15))
            p.setPen(QPen(_c(col, 0.9), 1))
            p.setBrush(g)
            p.drawRect(front)
            top_face = QPainterPath(QPointF(x, base_y - h))
            top_face.lineTo(x + depth, base_y - h - depth * 0.6)
            top_face.lineTo(x + bw + depth, base_y - h - depth * 0.6)
            top_face.lineTo(x + bw, base_y - h)
            top_face.closeSubpath()
            p.setBrush(_c(col, 0.55))
            p.drawPath(top_face)
            side = QPainterPath(QPointF(x + bw, base_y - h))
            side.lineTo(x + bw + depth, base_y - h - depth * 0.6)
            side.lineTo(x + bw + depth, base_y - depth * 0.6)
            side.lineTo(x + bw, base_y)
            side.closeSubpath()
            p.setBrush(_c(col, 0.25))
            p.drawPath(side)
            fs = max(6, int(r.height() * 0.026))
            p.setFont(QFont("Inter", fs, QFont.Weight.Bold))
            p.setPen(_c(col, 1))
            float_y = base_y - h - depth - 8 - 4 * math.sin(t * 2 + i)
            p.drawText(QRectF(x - 20, float_y - fs * 2, bw + 40, fs * 2), Qt.AlignmentFlag.AlignCenter, f"{s:.2f}")
            p.setPen(_c(CYAN, 0.8))
            p.drawText(QRectF(x - 20, base_y + 6, bw + 40, fs * 2.2), Qt.AlignmentFlag.AlignCenter, code)
        p.setPen(QPen(_c(CYAN, 0.4), 1))
        p.drawLine(QPointF(x0 - 10, base_y), QPointF(x0 + span + 10, base_y))
        self._title(p, r, "RESULTS", "raw model scores · session data", small)

    def _assistant(self, p: QPainter, r: QRectF, t: float, small: bool) -> None:
        st = self.data.assistant_state
        col = {"listening": TEAL, "processing": VIOLET, "speaking": CYAN, "error": RED}.get(st, CYAN)
        c = r.center()
        base = min(r.width(), r.height()) * 0.16
        speed = {"idle": 1.0, "listening": 2.2, "processing": 3.5, "speaking": 2.8, "error": 0.6}.get(st, 1.0)
        pulse = 1 + 0.06 * math.sin(t * speed * 2)
        glow = QRadialGradient(c, base * 3)
        glow.setColorAt(0, _c(col, 0.35))
        glow.setColorAt(1, _c(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(c, base * 3, base * 3)
        for k in range(4):
            rr = base * (1.3 + 0.3 * k) * pulse
            p.setPen(QPen(_c(col, 0.5 - 0.1 * k), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if st == "processing":
                p.drawArc(QRectF(c.x() - rr, c.y() - rr, 2 * rr, 2 * rr), int((t * 150 * (k + 1)) % 360) * 16, 200 * 16)
            else:
                p.drawEllipse(c, rr, rr * (0.35 if k % 2 else 1.0))
        if st == "listening":
            for k in range(3):
                ph = (t * 0.9 + k / 3) % 1
                p.setPen(QPen(_c(col, 0.6 * (1 - ph)), 2))
                p.drawEllipse(c, base * (1 + 1.6 * ph), base * (1 + 1.6 * ph))
        core = QRadialGradient(QPointF(c.x() - base * 0.3, c.y() - base * 0.3), base * 1.3)
        core.setColorAt(0, QColor("#FFFFFF"))
        core.setColorAt(0.3, col)
        core.setColorAt(1, QColor("#000000"))
        p.setBrush(core)
        p.setPen(QPen(col, 1.5))
        p.drawEllipse(c, base * pulse, base * pulse)
        if st == "speaking":
            path = QPainterPath()
            for i in range(41):
                x = c.x() - base * 2.2 + 4.4 * base * i / 40
                amp = base * 0.5 * math.sin(i / 40 * math.pi) * math.sin(t * 9 + i * 0.6)
                (path.moveTo if i == 0 else path.lineTo)(QPointF(x, c.y() + base * 2.0 + amp))
            p.setPen(QPen(_c(col, 0.9), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        self._title(p, r, "ASSISTANT", st, small)

    def _title(self, p: QPainter, r: QRectF, title: str, sub: str, small: bool) -> None:
        fs = max(7, int(r.height() * (0.05 if small else 0.034)))
        p.setPen(_c(CYAN, 0.95))
        p.setFont(QFont("Inter", fs, QFont.Weight.Bold))
        p.drawText(QRectF(r.left(), r.top() + r.height() * 0.04, r.width(), fs * 2),
                   Qt.AlignmentFlag.AlignHCenter, title)
        if not small:
            p.setPen(_c(CYAN, 0.55))
            p.setFont(QFont("Inter", max(6, int(fs * 0.55))))
            p.drawText(QRectF(r.left(), r.top() + r.height() * 0.04 + fs * 2, r.width(), fs * 1.6),
                       Qt.AlignmentFlag.AlignHCenter, sub.upper())
