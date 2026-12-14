"""Navigation sidebar."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from config.theme import P, qcolor
from gui import icons
from gui.widgets import Pill, label

NAV_ITEMS: list[tuple[str, str, str, str]] = [
    # key, text, icon, section
    ("dashboard", "Dashboard", "dashboard", "WORKSPACE"),
    ("viewer", "Retina Viewer", "eye", "WORKSPACE"),
    ("results", "Analysis Results", "results", "WORKSPACE"),
    ("assistant", "AI Assistant", "assistant", "INTELLIGENCE"),
    ("reports", "PDF Reports", "report", "INTELLIGENCE"),
    ("hologram", "Hologram Studio", "hologram", "INTELLIGENCE"),
    ("settings", "Settings", "settings", "SYSTEM"),
]


class LogoMark(QWidget):
    """Painted SMART EYE mark: gradient tile with a stylised iris."""

    def __init__(self, size: int = 40) -> None:
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _e) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        r = QRectF(0, 0, s, s)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, qcolor(P.cyan))
        g.setColorAt(1, qcolor(P.teal))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, s * 0.28, s * 0.28)
        c = QPointF(s / 2, s / 2)
        path = QPainterPath()
        path.moveTo(s * 0.14, s / 2)
        path.quadTo(s / 2, s * 0.12, s * 0.86, s / 2)
        path.quadTo(s / 2, s * 0.88, s * 0.14, s / 2)
        p.setBrush(qcolor("#05202A"))
        p.drawPath(path)
        iris = QRadialGradient(c, s * 0.17)
        iris.setColorAt(0, qcolor("#FFFFFF"))
        iris.setColorAt(0.45, qcolor(P.cyan))
        iris.setColorAt(1, qcolor(P.cyan_dark))
        p.setBrush(iris)
        p.drawEllipse(c, s * 0.16, s * 0.16)
        p.setBrush(qcolor("#05202A"))
        p.drawEllipse(c, s * 0.06, s * 0.06)
        p.setPen(QPen(qcolor("#FFFFFF", 0.9), 1.2))
        p.drawPoint(QPointF(c.x() - s * 0.05, c.y() - s * 0.05))
        p.end()


class Sidebar(QFrame):
    navigate = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(244)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 20, 14, 16)
        lay.setSpacing(2)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        brand.addWidget(LogoMark(40))
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("SMART EYE 2.0", "AppName"))
        names.addWidget(label("Retinal AI Screening", "AppTag"))
        brand.addLayout(names)
        brand.addStretch()
        lay.addLayout(brand)
        lay.addSpacing(14)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        section = None
        for key, text, icon_name, sec in NAV_ITEMS:
            if sec != section:
                section = sec
                lay.addWidget(label(sec, "NavSection"))
            b = QPushButton("  " + text)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIcon(icons.icon(icon_name, P.muted, P.cyan))
            b.setIconSize(b.iconSize().expandedTo(b.iconSize()))
            b.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        lay.addStretch()

        footer = QFrame()
        footer.setObjectName("SidebarFooter")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        fl = QVBoxLayout(footer)
        fl.setContentsMargins(12, 12, 12, 12)
        fl.setSpacing(8)
        fl.addWidget(label("SYSTEM STATUS", "NavSection"))
        fl.itemAt(0).widget().setStyleSheet("padding: 0;")
        self.inference_pill = Pill("Inference: Mock", "mock")
        self.gemini_pill = Pill("Gemini: not set", "neutral")
        self.assistant_pill = Pill("Assistant: Idle", "info")
        for w in (self.inference_pill, self.gemini_pill, self.assistant_pill):
            fl.addWidget(w)
        lay.addWidget(footer)
        lay.addSpacing(6)
        ver = label("v0.2 · Phase 2 GUI · Ibrahim", "Dim")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(ver)

    def set_active(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)
