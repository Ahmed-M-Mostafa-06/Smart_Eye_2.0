"""PDF Reports: contents checklist, options, live layout preview, generated files.

Phase 2 shows the report layout preview from the real session object.
The ReportLab engine (Arabic + English, multi-page) is implemented in Phase 5.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QListWidget, QVBoxLayout, QWidget,
)

from config.settings import MEDICAL_DISCLAIMER
from config.theme import P, qcolor
from core.app_state import AppState
from gui.base_page import Page
from gui.widgets import Card, Pill, button, label

SECTIONS = [
    ("logo", "SMART EYE 2.0 logo"), ("title", "Report title"), ("session", "Session ID"),
    ("date", "Analysis date"), ("image", "Original retinal image"), ("quality", "Image quality assessment"),
    ("qstatus", "Quality status"), ("labels", "Predicted labels"), ("scores", "Prediction scores"),
    ("gradcam", "Grad-CAM heatmap"), ("model", "Model information"), ("explain", "Educational explanation"),
    ("disclaimer", "Medical disclaimer"),
]


class A4Preview(QWidget):
    """Painted thumbnail of the report's first page (layout draft)."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(420, 594)
        self.session = None
        self.include_cam = True
        self.bilingual = False

    def set_session(self, s, include_cam: bool, bilingual: bool) -> None:  # noqa: ANN001
        self.session, self.include_cam, self.bilingual = s, include_cam, bilingual
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        W, H = self.width(), self.height()
        ph = min(H - 20, (W - 20) * 297 / 210)
        pw = ph * 210 / 297
        x0, y0 = (W - pw) / 2, (H - ph) / 2
        page = QRectF(x0, y0, pw, ph)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("#000000", 0.35))
        p.drawRoundedRect(page.translated(0, 6), 6, 6)
        p.setBrush(qcolor("#FFFFFF"))
        p.drawRoundedRect(page, 4, 4)
        u = pw / 100  # 1 unit = 1% of page width
        s = self.session
        navy, cyan, grey, ink = qcolor("#0B1A33"), qcolor("#0EA5B7"), qcolor("#8A94A6"), qcolor("#1B2333")

        # header band
        p.setBrush(navy)
        p.drawRect(QRectF(x0, y0, pw, 13 * u))
        p.setBrush(cyan)
        p.drawRoundedRect(QRectF(x0 + 5 * u, y0 + 3.5 * u, 6 * u, 6 * u), 1.4 * u, 1.4 * u)
        p.setPen(qcolor("#FFFFFF"))
        p.setFont(QFont("Inter", max(6, int(3.0 * u)), QFont.Weight.Bold))
        p.drawText(QRectF(x0 + 13 * u, y0 + 2.5 * u, 60 * u, 5 * u), Qt.AlignmentFlag.AlignVCenter, "SMART EYE 2.0")
        p.setFont(QFont("Inter", max(5, int(1.9 * u))))
        sub = "Retinal Screening Report" + (" · تقرير فحص قاع العين" if self.bilingual else "")
        p.drawText(QRectF(x0 + 13 * u, y0 + 7 * u, 80 * u, 4 * u), Qt.AlignmentFlag.AlignVCenter, sub)

        def text(y: float, t: str, size: float = 1.8, bold: bool = False, color=ink, x: float = 6) -> None:  # noqa: ANN001
            p.setPen(color)
            p.setFont(QFont("Inter", max(4, int(size * u)), QFont.Weight.Bold if bold else QFont.Weight.Normal))
            p.drawText(QRectF(x0 + x * u, y0 + y * u, 88 * u, size * 2 * u), Qt.AlignmentFlag.AlignVCenter, t)

        sid = s.session_id if s else "SE-XXXXXXXXXX"
        try:
            date = datetime.fromisoformat(s.created_at).astimezone().strftime("%Y-%m-%d %H:%M") if s else "—"
        except ValueError:
            date = "—"
        text(16, f"Session  {sid}      Date  {date}", 1.6, color=grey)
        p.setPen(QPen(qcolor("#E3E8F0"), 1))
        p.drawLine(QPointF(x0 + 6 * u, y0 + 21 * u), QPointF(x0 + 94 * u, y0 + 21 * u))

        # image + quality
        img_r = QRectF(x0 + 6 * u, y0 + 24 * u, 34 * u, 34 * u)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("#0B1220"))
        p.drawRoundedRect(img_r, u, u)
        if s and s.image_path:
            px = QPixmap(s.image_path)
            if not px.isNull():
                p.drawPixmap(img_r.toRect(), px)
        text(24, "Image quality", 1.9, True, x=44)
        q = s.quality.status.value.upper() if s and s.quality else "NOT ASSESSED"
        text(28, f"Status: {q}", 1.6, x=44)
        if s and s.quality and s.quality.score is not None:
            text(31.5, f"Score: {s.quality.score}", 1.6, x=44)
        text(37, "Model information", 1.9, True, x=44)
        mv = s.prediction.model_version if s and s.prediction else "—"
        text(41, f"Model: MobileNetV2 multi-label", 1.5, x=44, color=grey)
        text(44.5, f"Version: {mv}"[:48], 1.5, x=44, color=grey)

        # scores
        text(61, "Prediction scores (raw sigmoid outputs)", 1.9, True)
        y = 66.0
        labels = s.prediction.labels if s and s.prediction else []
        for lp in labels:
            text(y - 0.6, f"{lp.name}", 1.45)
            track = QRectF(x0 + 46 * u, y0 + y * u, 38 * u, 1.6 * u)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor("#E8EDF4"))
            p.drawRoundedRect(track, 0.8 * u, 0.8 * u)
            p.setBrush(cyan if not s.is_mock else qcolor("#E0A02E"))
            p.drawRoundedRect(QRectF(track.x(), track.y(), track.width() * lp.score, track.height()), 0.8 * u, 0.8 * u)
            text(y - 0.6, f"{lp.score:.4f}", 1.45, x=86)
            y += 4.2
        if not labels:
            text(y, "No model results in this session yet.", 1.6, color=grey)
            y += 5

        if self.include_cam and s and s.gradcam and s.gradcam.overlay_path:
            text(y + 2, "Grad-CAM (explanation aid)", 1.9, True)
            cam = QPixmap(s.gradcam.overlay_path)
            r = QRectF(x0 + 6 * u, y0 + (y + 7) * u, 24 * u, 24 * u)
            if not cam.isNull():
                p.drawPixmap(r.toRect(), cam)

        # disclaimer footer
        foot = QRectF(x0 + 5 * u, y0 + ph - 15 * u, 90 * u, 10 * u)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("#FFF6E5"))
        p.drawRoundedRect(foot, u, u)
        p.setPen(qcolor("#8A5A00"))
        p.setFont(QFont("Inter", max(4, int(1.35 * u))))
        p.drawText(foot.adjusted(2 * u, u, -2 * u, -u), Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignVCenter,
                   MEDICAL_DISCLAIMER)

        if s and s.is_mock:
            p.save()
            p.translate(page.center())
            p.rotate(-35)
            p.setPen(qcolor("#E0A02E", 0.30))
            p.setFont(QFont("Inter", int(11 * u), QFont.Weight.Black))
            p.drawText(QRectF(-60 * u, -10 * u, 120 * u, 20 * u), Qt.AlignmentFlag.AlignCenter, "MOCK DATA")
            p.restore()
        p.end()


class ReportsPage(Page):
    key = "reports"
    title = "PDF Reports"
    subtitle = "Build a professional report from the current session’s real data"

    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        row = QHBoxLayout()
        row.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(16)
        self.contents = Card("Report contents", "Each section is filled from the session object, never from Gemini",
                             "report")
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(7)
        self.section_pills: dict[str, Pill] = {}
        for i, (key, name) in enumerate(SECTIONS):
            self.grid.addWidget(label(f"{i + 1:02d}", "Dim"), i, 0)
            self.grid.addWidget(label(name, "ValLabel"), i, 1)
            pill = Pill("", "neutral")
            self.section_pills[key] = pill
            self.grid.addWidget(pill, i, 2, Qt.AlignmentFlag.AlignRight)
        self.grid.setColumnStretch(1, 1)
        self.contents.add_layout(self.grid)
        left.addWidget(self.contents)

        opts = Card("Options & export", None, "settings")
        og = QGridLayout()
        og.setVerticalSpacing(10)
        og.addWidget(label("Language", "KeyLabel"), 0, 0)
        self.lang = QComboBox()
        self.lang.addItems(["English", "English + العربية"])
        og.addWidget(self.lang, 0, 1)
        self.cb_cam = QCheckBox("Include Grad-CAM heatmap")
        self.cb_cam.setChecked(True)
        self.cb_chat = QCheckBox("Include assistant explanation (labelled as educational)")
        og.addWidget(self.cb_cam, 1, 0, 1, 2)
        og.addWidget(self.cb_chat, 2, 0, 1, 2)
        opts.add_layout(og)
        btns = QHBoxLayout()
        self.btn_generate = button("Generate PDF", "download", "Primary",
                                   "The ReportLab PDF engine is implemented in Phase 5")
        self.btn_generate.setEnabled(False)
        self.btn_folder = button("Reports folder", "folder")
        self.btn_folder.clicked.connect(self._open_folder)
        btns.addWidget(self.btn_generate)
        btns.addWidget(self.btn_folder)
        btns.addStretch()
        opts.add_layout(btns)
        self.gen_note = label("PDF generation is enabled in Phase 5. The preview shows the planned layout.", "Dim",
                              wrap=True)
        opts.add(self.gen_note)
        left.addWidget(opts)

        hist = Card("Generated reports", None, "clock")
        self.list = QListWidget()
        self.list.setMaximumHeight(90)
        self.list_empty = label("No reports generated yet.", "Dim")
        hist.add(self.list)
        hist.add(self.list_empty)
        self.list.hide()
        left.addWidget(hist)
        left.addStretch()
        lw = QWidget()
        lw.setLayout(left)
        row.addWidget(lw, 5)

        prev = Card("Live preview", "Page 1 · layout draft for Ahmed’s review", "eye")
        self.preview_pill = Pill("", "neutral")
        prev.add_header_widget(self.preview_pill)
        self.preview = A4Preview()
        prev.add(self.preview, 1)
        row.addWidget(prev, 4)
        self.body.addLayout(row)
        self.body.addStretch()

        self.cb_cam.toggled.connect(lambda _v: self.refresh())
        self.lang.currentIndexChanged.connect(lambda _i: self.refresh())
        state.session_changed.connect(lambda _s: self.refresh())
        state.conversation_changed.connect(self.refresh)
        self.refresh()

    def _open_folder(self) -> None:
        folder = Path(self.state.settings.reports_dir)
        folder.mkdir(parents=True, exist_ok=True)
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self.state.notify.emit("info" if ok else "warning",
                               f"Reports folder: {folder}" if ok else f"Could not open {folder}")

    def section_status(self) -> dict[str, tuple[str, str]]:
        s = self.state.session
        mock = bool(s and s.is_mock)
        have = lambda cond: (("MOCK", "mock") if mock else ("Ready", "success")) if cond else ("Missing", "neutral")  # noqa: E731
        st: dict[str, tuple[str, str]] = {
            "logo": ("Ready", "success"), "title": ("Ready", "success"), "disclaimer": ("Ready", "success"),
            "session": ("Ready", "success") if s else ("Missing", "neutral"),
            "date": ("Ready", "success") if s else ("Missing", "neutral"),
            "image": ("Ready", "success") if s and s.image_path else ("Missing", "neutral"),
        }
        q = bool(s and s.quality)
        st["quality"] = have(q)
        st["qstatus"] = have(q)
        p = bool(s and s.prediction)
        st["labels"] = have(p) if p and any(lp.threshold is not None for lp in s.prediction.labels) else (
            ("No thresholds", "warning") if p else ("Missing", "neutral"))
        st["scores"] = have(p)
        st["gradcam"] = (have(bool(s and s.gradcam)) if self.cb_cam.isChecked() else ("Excluded", "neutral"))
        st["model"] = have(p)
        st["explain"] = ("Phase 4/5", "violet")
        return st

    def refresh(self) -> None:
        for key, (txt, tone) in self.section_status().items():
            self.section_pills[key].set(txt, tone)
        s = self.state.session
        self.preview.set_session(s, self.cb_cam.isChecked(), self.lang.currentIndex() == 1)
        if s is None:
            self.preview_pill.set("No session", "neutral")
        elif s.is_mock:
            self.preview_pill.set("MOCK watermark on", "mock")
        else:
            self.preview_pill.set(s.session_id, "info")
