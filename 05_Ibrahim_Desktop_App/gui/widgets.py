"""Reusable UI components shared by every page."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable, Sequence

import shiboken6
from PySide6.QtCore import (
    Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal,
)
from PySide6.QtGui import (
    QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QGraphicsPixmapItem,
    QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from config.theme import P, qcolor, rgba
from gui import icons

TONES = {
    "neutral": (P.muted, P.surface3),
    "info": (P.cyan, P.cyan),
    "success": (P.success, P.success),
    "warning": (P.warning, P.warning),
    "danger": (P.danger, P.danger),
    "mock": (P.warning, P.warning),
    "violet": (P.violet, P.violet),
}


# ----------------------------------------------------------------- basics --
def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def divider() -> QFrame:
    f = QFrame()
    f.setObjectName("Divider")
    return f


def button(text: str, icon_name: str | None = None, kind: str | None = None,
           tooltip: str | None = None, icon_color: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if icon_name:
        color = icon_color or ("#04212B" if kind == "Primary" else P.muted)
        b.setIcon(icons.icon(icon_name, color, P.text))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        b.setToolTip(tooltip)
    return b


def icon_label(name: str, color: str = P.cyan, size: int = 18) -> QLabel:
    lb = QLabel()
    lb.setPixmap(icons.pixmap(name, color, size))
    lb.setFixedSize(size, size)
    return lb


class Pill(QLabel):
    """Small rounded status chip."""

    def __init__(self, text: str = "", tone: str = "neutral", dot: bool = True) -> None:
        super().__init__()
        self._dot = dot
        self.set(text, tone)

    def set(self, text: str, tone: str = "neutral") -> None:
        fg, bg = TONES.get(tone, TONES["neutral"])
        self.tone = tone
        prefix = "● " if self._dot else ""
        self.setText(prefix + text)
        alpha = 0.55 if tone == "neutral" else 0.13
        border = rgba(fg, 0.35) if tone != "neutral" else P.border
        self.setStyleSheet(
            f"QLabel {{ color: {fg}; background: {rgba(bg, alpha)}; border: 1px solid {border};"
            f" border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 600; }}"
        )
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class MockBadge(Pill):
    def __init__(self, text: str = "MOCK DATA") -> None:
        super().__init__(text, "mock", dot=False)
        self.setToolTip("Demo data — not produced by the trained SMART EYE model.")
        self.setText("◆ " + text)


def shadow(widget: QWidget, blur: int = 36, alpha: float = 0.45, dy: int = 10) -> None:
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(qcolor("#000000", alpha))
    widget.setGraphicsEffect(eff)


class Card(QFrame):
    """Glass card with optional header (icon, title, subtitle, right-side widgets)."""

    def __init__(self, title: str | None = None, subtitle: str | None = None,
                 icon_name: str | None = None, padding: int = 18, spacing: int = 12) -> None:
        super().__init__()
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(padding, padding, padding, padding)
        outer.setSpacing(spacing)
        self.header = QHBoxLayout()
        self.header.setSpacing(10)
        self.title_label: QLabel | None = None
        if title:
            if icon_name:
                chip = QLabel()
                chip.setFixedSize(30, 30)
                chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
                chip.setPixmap(icons.pixmap(icon_name, P.cyan, 16))
                chip.setStyleSheet(f"background: {rgba(P.cyan, 0.10)}; border: 1px solid {rgba(P.cyan, 0.22)};"
                                   f" border-radius: 9px;")
                self.header.addWidget(chip)
            tbox = QVBoxLayout()
            tbox.setSpacing(1)
            self.title_label = label(title, "CardTitle")
            tbox.addWidget(self.title_label)
            if subtitle:
                self.subtitle_label = label(subtitle, "CardSubtitle", wrap=True)
                tbox.addWidget(self.subtitle_label)
            self.header.addLayout(tbox, 1)
            outer.addLayout(self.header)
        self.body = QVBoxLayout()
        self.body.setSpacing(spacing)
        outer.addLayout(self.body, 1)

    def add_header_widget(self, w: QWidget) -> None:
        self.header.addWidget(w, 0, Qt.AlignmentFlag.AlignTop)

    def add(self, w: QWidget | None = None, stretch: int = 0) -> QWidget | None:
        if w is not None:
            self.body.addWidget(w, stretch)
        return w

    def add_layout(self, lay, stretch: int = 0) -> None:  # noqa: ANN001
        self.body.addLayout(lay, stretch)


class KeyValueGrid(QWidget):
    def __init__(self, columns: int = 1) -> None:
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(18)
        self._grid.setVerticalSpacing(9)
        self._columns = columns
        self._labels: dict[str, QLabel] = {}

    def set_items(self, items: Iterable[tuple[str, str]]) -> None:
        while self._grid.count():
            it = self._grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._labels.clear()
        for i, (k, v) in enumerate(items):
            r, c = divmod(i, self._columns)
            kl, vl = label(k, "KeyLabel"), label(v, "ValLabel", wrap=True)
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._grid.addWidget(kl, r, c * 2)
            self._grid.addWidget(vl, r, c * 2 + 1)
            self._labels[k] = vl
        for c in range(self._columns):
            self._grid.setColumnStretch(c * 2 + 1, 1)

    def value(self, key: str) -> str:
        return self._labels[key].text()


class Segmented(QFrame):
    """Pill-style segmented control."""

    changed = Signal(str)

    def __init__(self, options: Sequence[tuple[str, str]], current: str | None = None) -> None:
        super().__init__()
        self.setObjectName("SegmentBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._emit(k))
            self.group.addButton(b)
            lay.addWidget(b)
            self.buttons[key] = b
        self.set_current(current or options[0][0], emit=False)

    @property
    def current(self) -> str:
        for k, b in self.buttons.items():
            if b.isChecked():
                return k
        return ""

    def set_current(self, key: str, emit: bool = True) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)
            if emit:
                self.changed.emit(key)

    def _emit(self, key: str) -> None:
        self.changed.emit(key)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str, action: QPushButton | None = None) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(10)
        ring = QLabel()
        ring.setFixedSize(64, 64)
        ring.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ring.setPixmap(icons.pixmap(icon_name, P.cyan, 28))
        ring.setStyleSheet(f"background: {rgba(P.cyan, 0.08)}; border: 1px solid {rgba(P.cyan, 0.25)};"
                           f" border-radius: 32px;")
        lay.addWidget(ring, 0, Qt.AlignmentFlag.AlignHCenter)
        t = label(title, "CardTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        d = label(text, "Muted", wrap=True)
        d.setAlignment(Qt.AlignmentFlag.AlignCenter)
        d.setMaximumWidth(380)
        lay.addWidget(d, 0, Qt.AlignmentFlag.AlignHCenter)
        if action:
            lay.addSpacing(4)
            lay.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)


# ------------------------------------------------------------ image view --
class ImageView(QGraphicsView):
    """Zoomable / pannable image viewer (wheel = zoom, drag = pan)."""

    zoom_changed = Signal(float)
    MIN_ZOOM, MAX_ZOOM = 0.05, 16.0

    def __init__(self, placeholder: str = "No image") -> None:
        super().__init__()
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._item: QGraphicsPixmapItem | None = None
        self._overlay: QGraphicsPixmapItem | None = None
        self._zoom = 1.0
        self._auto_fit = True  # keep fitting on resize until the user zooms manually
        self._placeholder = placeholder
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumSize(200, 200)

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def has_image(self) -> bool:
        return self._item is not None

    def set_pixmap(self, px: QPixmap | None) -> None:
        self._scene.clear()
        self._item = self._overlay = None
        if px is None or px.isNull():
            self.viewport().update()
            return
        self._item = self._scene.addPixmap(px)
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.setSceneRect(QRectF(px.rect()))
        QTimer.singleShot(0, self.fit)

    def set_image_path(self, path: str | Path | None) -> None:
        self.set_pixmap(QPixmap(str(path)) if path else None)

    def set_overlay(self, path: str | None, opacity: float = 0.5) -> None:
        if self._overlay is not None:
            self._scene.removeItem(self._overlay)
            self._overlay = None
        if path and self._item is not None:
            px = QPixmap(path)
            if not px.isNull():
                px = px.scaled(self._item.pixmap().size())
                self._overlay = self._scene.addPixmap(px)
                self._overlay.setOpacity(opacity)

    def set_overlay_opacity(self, value: float) -> None:
        if self._overlay is not None:
            self._overlay.setOpacity(value)

    def _apply(self, factor: float, manual: bool = True) -> None:
        if manual:
            self._auto_fit = False
        new = max(self.MIN_ZOOM, min(self.MAX_ZOOM, self._zoom * factor))
        factor = new / self._zoom
        self.scale(factor, factor)
        self._zoom = new
        self.zoom_changed.emit(self._zoom)

    def zoom_in(self) -> None:
        self._apply(1.25)

    def zoom_out(self) -> None:
        self._apply(0.8)

    def set_zoom(self, z: float) -> None:
        self._apply(z / self._zoom)

    def fit(self) -> None:
        if self._item is None:
            return
        self._auto_fit = True
        self.resetTransform()
        self.fitInView(self._item, Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom = self.transform().m11()
        self.zoom_changed.emit(self._zoom)

    def resizeEvent(self, e) -> None:  # noqa: ANN001
        super().resizeEvent(e)
        if self._auto_fit and self._item is not None:
            self.fit()

    def showEvent(self, e) -> None:  # noqa: ANN001
        super().showEvent(e)
        if self._auto_fit and self._item is not None:
            QTimer.singleShot(0, self.fit)

    def wheelEvent(self, e) -> None:  # noqa: ANN001
        if self._item is not None:
            self._apply(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        if self._item is None:
            painter.save()
            painter.resetTransform()
            painter.setPen(qcolor(P.dim))
            f = QFont("Inter", 11)
            painter.setFont(f)
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder)
            painter.restore()


# ------------------------------------------------------------- score bars --
class ScoreBars(QWidget):
    """Horizontal bar chart of raw sigmoid scores (values shown unaltered)."""

    def __init__(self) -> None:
        super().__init__()
        self._rows: list[tuple[str, str, float, float | None]] = []
        self._mock = False
        self.setMinimumHeight(60)

    def set_data(self, rows: list[tuple[str, str, float, float | None]], mock: bool) -> None:
        self._rows = rows
        self._mock = mock
        self.setMinimumHeight(28 + 34 * len(rows))
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        name_w, val_w, row_h = 220, 74, 34
        bar_x, bar_w = name_w + 8, max(40, w - name_w - val_w - 16)
        f = QFont("Inter", 9)
        p.setFont(f)
        # grid
        for i in range(5):
            x = bar_x + bar_w * i / 4
            p.setPen(QPen(qcolor(P.border_soft), 1, Qt.PenStyle.DashLine))
            p.drawLine(int(x), 4, int(x), 4 + row_h * len(self._rows))
            p.setPen(qcolor(P.dim))
            p.drawText(QRectF(x - 20, 6 + row_h * len(self._rows), 40, 16), Qt.AlignmentFlag.AlignCenter,
                       f"{i / 4:.2f}")
        top_score = max((r[2] for r in self._rows), default=0)
        for i, (code, name, score, thr) in enumerate(self._rows):
            y = 4 + i * row_h
            p.setPen(qcolor(P.text))
            p.setFont(QFont("Inter", 9, QFont.Weight.Medium))
            p.drawText(QRectF(0, y, name_w, row_h), Qt.AlignmentFlag.AlignVCenter, f"{name}")
            p.setPen(qcolor(P.dim))
            p.setFont(QFont("Inter", 8, QFont.Weight.DemiBold))
            p.drawText(QRectF(name_w - 26, y, 24, row_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, code)
            track = QRectF(bar_x, y + 11, bar_w, 12)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(P.border_soft))
            p.drawRoundedRect(track, 6, 6)
            fill = QRectF(bar_x, y + 11, max(3.0, bar_w * score), 12)
            g = QLinearGradient(fill.topLeft(), fill.topRight())
            hi = score == top_score
            g.setColorAt(0, qcolor(P.cyan_dark if not hi else P.cyan, 0.9))
            g.setColorAt(1, qcolor(P.cyan if not hi else P.teal, 1.0))
            if self._mock:
                g.setColorAt(0, qcolor(P.warning, 0.45 if not hi else 0.75))
                g.setColorAt(1, qcolor(P.warning, 0.75 if not hi else 1.0))
            p.setBrush(QBrush(g))
            p.drawRoundedRect(fill, 6, 6)
            if thr is not None:
                tx = bar_x + bar_w * thr
                p.setPen(QPen(qcolor(P.text), 2))
                p.drawLine(int(tx), int(y + 7), int(tx), int(y + 27))
            p.setPen(qcolor(P.text))
            p.setFont(QFont("Inter", 9, QFont.Weight.DemiBold))
            p.drawText(QRectF(bar_x + bar_w + 8, y, val_w, row_h), Qt.AlignmentFlag.AlignVCenter, f"{score:.4f}")
        p.end()


# ---------------------------------------------------------------- stepper --
class Stepper(QWidget):
    """Pipeline progress: Upload → Quality → Model → Grad-CAM → Assistant → Report."""

    def __init__(self, steps: Sequence[str]) -> None:
        super().__init__()
        self.steps = list(steps)
        self.states = ["todo"] * len(self.steps)  # todo | active | done | mock | blocked
        self.setMinimumHeight(64)

    def set_states(self, states: Sequence[str]) -> None:
        self.states = list(states)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.steps)
        w = self.width()
        margin = 40
        xs = [margin + (w - 2 * margin) * i / max(1, n - 1) for i in range(n)]
        cy = 18
        colors = {"done": P.teal, "mock": P.warning, "active": P.cyan, "todo": P.border, "blocked": P.dim}
        for i in range(n - 1):
            c = colors["done"] if self.states[i] in ("done", "mock") else P.border
            p.setPen(QPen(qcolor(c, 0.8), 2))
            p.drawLine(QPointF(xs[i] + 12, cy), QPointF(xs[i + 1] - 12, cy))
        for i, (x, name, st) in enumerate(zip(xs, self.steps, self.states)):
            c = qcolor(colors.get(st, P.border))
            if st == "active":
                p.setBrush(qcolor(P.cyan, 0.18))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(x, cy), 17, 17)
            p.setBrush(c if st in ("done", "mock", "active") else qcolor(P.surface))
            p.setPen(QPen(c, 2))
            p.drawEllipse(QPointF(x, cy), 10, 10)
            if st in ("done", "mock"):
                p.setPen(QPen(qcolor(P.bg0), 2.2))
                p.drawLine(QPointF(x - 4, cy), QPointF(x - 1, cy + 3))
                p.drawLine(QPointF(x - 1, cy + 3), QPointF(x + 4.5, cy - 3.5))
            p.setPen(qcolor(P.text if st != "todo" else P.dim))
            p.setFont(QFont("Inter", 8, QFont.Weight.DemiBold if st != "todo" else QFont.Weight.Normal))
            text = name + (" · mock" if st == "mock" else "")
            p.drawText(QRectF(x - 60, cy + 16, 120, 18), Qt.AlignmentFlag.AlignCenter, text)
        p.end()


# --------------------------------------------------------------- ring gauge --
class RingGauge(QWidget):
    def __init__(self, size: int = 92) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self._value: float | None = None
        self._color = P.cyan
        self._caption = ""

    def set_value(self, value: float | None, color: str = P.cyan, caption: str = "") -> None:
        self._value, self._color, self._caption = value, color, caption
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(7, 7, self.width() - 14, self.height() - 14)
        p.setPen(QPen(qcolor(P.border), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 0, 360 * 16)
        if self._value is not None:
            p.setPen(QPen(qcolor(self._color), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 90 * 16, -int(360 * 16 * max(0.0, min(1.0, self._value))))
        p.setPen(qcolor(P.text))
        p.setFont(QFont("Inter", 12, QFont.Weight.Bold))
        p.drawText(self.rect().adjusted(0, -6, 0, -6), Qt.AlignmentFlag.AlignCenter,
                   "—" if self._value is None else f"{self._value:.2f}")
        p.setPen(qcolor(P.dim))
        p.setFont(QFont("Inter", 7))
        p.drawText(self.rect().adjusted(0, 22, 0, 0), Qt.AlignmentFlag.AlignCenter, self._caption)
        p.end()


# ------------------------------------------------------------ assistant orb --
class AssistantOrb(QWidget):
    """Animated holographic orb reflecting the assistant state."""

    STATE_COLORS = {
        "idle": P.cyan, "listening": P.teal, "processing": P.violet, "speaking": P.cyan, "error": P.danger,
    }

    def __init__(self, size: int = 180) -> None:
        super().__init__()
        self.setMinimumSize(size, size)
        self.state = "idle"
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)
        self.animate = True

    def set_state(self, state: str) -> None:
        self.state = state
        self.update()

    def set_animated(self, on: bool) -> None:
        self.animate = on
        (self._timer.start(33) if on else self._timer.stop())
        self.update()

    def _tick(self) -> None:
        self._t += 0.033
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        base = min(self.width(), self.height()) * 0.28
        col = self.STATE_COLORS.get(self.state, P.cyan)
        t = self._t
        speed = {"idle": 1.0, "listening": 2.2, "processing": 3.5, "speaking": 2.8, "error": 0.6}[self.state]
        pulse = 1 + 0.05 * math.sin(t * speed * 2)
        # outer glow
        g = QRadialGradient(c, base * 2.2)
        g.setColorAt(0, qcolor(col, 0.30))
        g.setColorAt(0.5, qcolor(col, 0.07))
        g.setColorAt(1, qcolor(col, 0.0))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(c, base * 2.2, base * 2.2)
        # rings
        for k in range(3):
            rr = base * (1.25 + 0.22 * k) * pulse
            p.setPen(QPen(qcolor(col, 0.35 - 0.09 * k), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if self.state == "processing":
                start = int((t * 160 * (k + 1)) % 360) * 16
                p.drawArc(QRectF(c.x() - rr, c.y() - rr, 2 * rr, 2 * rr), start, 220 * 16)
            else:
                p.drawEllipse(c, rr, rr)
        # listening ripples
        if self.state == "listening":
            for k in range(3):
                ph = (t * 0.9 + k / 3) % 1.0
                rr = base * (1.0 + 1.1 * ph)
                p.setPen(QPen(qcolor(col, 0.5 * (1 - ph)), 2))
                p.drawEllipse(c, rr, rr)
        # core
        core = QRadialGradient(QPointF(c.x() - base * 0.3, c.y() - base * 0.35), base * 1.3)
        core.setColorAt(0, qcolor("#FFFFFF", 0.95))
        core.setColorAt(0.25, qcolor(col, 0.95))
        core.setColorAt(1, qcolor(P.bg0, 0.9))
        p.setPen(QPen(qcolor(col, 0.9), 1.5))
        p.setBrush(core)
        p.drawEllipse(c, base * pulse, base * pulse)
        # speaking waveform
        if self.state == "speaking":
            path = QPainterPath()
            n = 40
            for i in range(n + 1):
                x = c.x() - base * 0.7 + 1.4 * base * i / n
                amp = base * 0.25 * math.sin(i / n * math.pi) * math.sin(t * 9 + i * 0.7)
                (path.moveTo if i == 0 else path.lineTo)(QPointF(x, c.y() + amp))
            p.setPen(QPen(qcolor(P.bg0, 0.85), 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.end()


# ------------------------------------------------------------------ toasts --
class Toast(QFrame):
    def __init__(self, parent: QWidget, level: str, text: str) -> None:
        super().__init__(parent)
        tone = {"info": P.cyan, "success": P.success, "warning": P.warning, "error": P.danger}.get(level, P.cyan)
        icon_name = {"success": "check", "warning": "alert", "error": "alert"}.get(level, "info")
        self.setStyleSheet(f"QFrame {{ background: {P.surface2}; border: 1px solid {rgba(tone, 0.5)};"
                           f" border-radius: 12px; }} QLabel {{ background: transparent; border: none; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 16, 10)
        lay.setSpacing(10)
        lay.addWidget(icon_label(icon_name, tone, 16))
        msg = label(text, wrap=True)
        msg.setStyleSheet("font-size: 12.5px;")
        msg.setMaximumWidth(380)
        lay.addWidget(msg)
        self.adjustSize()
        shadow(self, 30, 0.5, 8)


class ToastManager:
    """Stacks transient notifications in the bottom-right corner."""

    def __init__(self, host: QWidget) -> None:
        self.host = host
        self.active: list[Toast] = []
        self.history: list[tuple[str, str]] = []

    def show(self, level: str, text: str, ms: int = 3200) -> None:
        self.history.append((level, text))
        t = Toast(self.host, level, text)
        self.active.append(t)
        self._relayout()
        t.show()
        t.raise_()
        # context object `t`: the timer is dropped automatically if the toast dies first
        QTimer.singleShot(ms, t, lambda: self._dismiss(t))

    def _dismiss(self, t: Toast) -> None:
        if t in self.active:
            self.active.remove(t)
            if shiboken6.isValid(t):
                t.deleteLater()
            self._relayout()

    def _relayout(self) -> None:
        self.active = [t for t in self.active if shiboken6.isValid(t)]
        if not shiboken6.isValid(self.host):
            return
        y = self.host.height() - 52
        for t in reversed(self.active):
            t.adjustSize()
            y -= t.height() + 10
            t.move(self.host.width() - t.width() - 24, y)


def fade_in(w: QWidget, ms: int = 220) -> QPropertyAnimation:
    eff = QGraphicsOpacityEffect(w)
    w.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", w)
    anim.setDuration(ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.finished.connect(lambda: w.setGraphicsEffect(None))
    anim.start()
    return anim
