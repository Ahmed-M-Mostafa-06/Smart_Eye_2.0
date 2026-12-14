"""Analysis Results: quality, raw model scores, Grad-CAM and how to read them."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from config.theme import P, rgba
from core.app_state import AppPhase, AppState
from gui.base_page import Page
from gui.widgets import (
    Card, EmptyState, KeyValueGrid, MockBadge, Pill, RingGauge, ScoreBars, button, icon_label, label,
)
from integration.schemas import QualityStatus


class Banner(QFrame):
    def __init__(self, tone: str, icon_name: str, text: str) -> None:
        super().__init__()
        self.setStyleSheet(f"QFrame {{ background: {rgba(tone, 0.10)}; border: 1px solid {rgba(tone, 0.40)};"
                           f" border-radius: 12px; }} QLabel {{ background: transparent; border: none; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.addWidget(icon_label(icon_name, tone, 18))
        self.text = label(text, wrap=True)
        self.text.setStyleSheet(f"color: {P.text}; font-size: 12.5px;")
        lay.addWidget(self.text, 1)


class ResultsPage(Page):
    key = "results"
    title = "Analysis Results"
    subtitle = "Raw outputs of the SMART EYE model — shown exactly as produced"

    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.btn_empty_viewer = button("Open Retina Viewer", "eye", "Primary")
        self.btn_empty_viewer.clicked.connect(lambda: self.navigate.emit("viewer"))
        self.empty = EmptyState(
            "results", "No results yet",
            "Load an image in the Retina Viewer and run the analysis. Results appear here for that session only.",
            self.btn_empty_viewer,
        )
        self.body.addWidget(self.empty)

        self.content = QWidget()
        cl = QVBoxLayout(self.content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(18)
        self.mock_banner = Banner(
            P.warning, "alert",
            "<b>MOCK DEMO DATA.</b> No trained model is loaded, so these numbers are generated for interface "
            "testing only. They are not model predictions and must not be interpreted.")
        cl.addWidget(self.mock_banner)
        self.reject_banner = Banner(P.danger, "alert", "")
        cl.addWidget(self.reject_banner)

        row = QHBoxLayout()
        row.setSpacing(16)
        # quality
        self.q_card = Card("Image quality", "Checked before the model runs", "check")
        qrow = QHBoxLayout()
        self.q_gauge = RingGauge(96)
        qrow.addWidget(self.q_gauge)
        qtxt = QVBoxLayout()
        self.q_pill = Pill("", "neutral")
        self.q_reason = label("", "Muted", wrap=True)
        qtxt.addWidget(self.q_pill, 0, Qt.AlignmentFlag.AlignLeft)
        qtxt.addWidget(self.q_reason)
        qtxt.addStretch()
        qrow.addLayout(qtxt, 1)
        self.q_card.add_layout(qrow)
        self.q_mock = MockBadge()
        self.q_card.add_header_widget(self.q_mock)
        row.addWidget(self.q_card, 1)
        # source
        self.src_card = Card("Result source", "Where these numbers came from", "cpu")
        self.src = KeyValueGrid()
        self.src_card.add(self.src)
        row.addWidget(self.src_card, 1)
        # grad-cam
        self.cam_card = Card("Grad-CAM", "Explanation aid — not a lesion map", "eye")
        self.cam_mock = MockBadge()
        self.cam_card.add_header_widget(self.cam_mock)
        camrow = QHBoxLayout()
        self.cam_img = QLabel()
        self.cam_img.setFixedSize(120, 120)
        self.cam_img.setStyleSheet(f"background: {P.bg0}; border: 1px solid {P.border}; border-radius: 10px;")
        self.cam_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        camrow.addWidget(self.cam_img)
        camtxt = QVBoxLayout()
        self.cam_info = label("", "Muted", wrap=True)
        camtxt.addWidget(self.cam_info)
        self.btn_cam_view = button("Open in viewer", "eye")
        self.btn_cam_view.clicked.connect(self._open_overlay)
        camtxt.addWidget(self.btn_cam_view, 0, Qt.AlignmentFlag.AlignLeft)
        camtxt.addStretch()
        camrow.addLayout(camtxt, 1)
        self.cam_card.add_layout(camrow)
        row.addWidget(self.cam_card, 1)
        cl.addLayout(row)

        # chart + table
        self.chart_card = Card("Prediction scores", "Sigmoid output per label (multi-label — several can be high)",
                               "results")
        self.chart_mock = MockBadge()
        self.chart_card.add_header_widget(self.chart_mock)
        self.chart = ScoreBars()
        self.chart_card.add(self.chart)
        self.thr_note = label("", "Dim", wrap=True)
        self.chart_card.add(self.thr_note)
        cl.addWidget(self.chart_card)

        lower = QHBoxLayout()
        lower.setSpacing(16)
        self.table_card = Card("Score table", "Full-precision values, in the model contract's label order", "layers")
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Code", "Label", "Raw score", "Threshold", "Above threshold"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_card.add(self.table)
        lower.addWidget(self.table_card, 3)

        self.explain = Card("How to read these outputs", None, "info")
        self.explain.add(label(
            "• <b>Raw score</b> is the model's sigmoid output for one label (0–1). It is <b>not</b> a calibrated "
            "medical probability.<br><br>"
            "• <b>Multi-label:</b> each label is scored independently, so several labels can be high at once.<br><br>"
            "• <b>Threshold</b> is chosen per label by Ahmed on the validation set. Until it is provided, no label "
            "is marked positive — only scores are shown.<br><br>"
            "• <b>Grad-CAM</b> highlights regions that influenced a score; it does not prove disease location.<br><br>"
            "• <b>Model prediction ≠ medical diagnosis.</b> Results must be reviewed by a qualified eye-care "
            "professional.", "Muted", wrap=True))
        actions = QHBoxLayout()
        b1 = button("Ask the assistant", "assistant")
        b1.clicked.connect(lambda: self.navigate.emit("assistant"))
        b2 = button("Create report", "report")
        b2.clicked.connect(lambda: self.navigate.emit("reports"))
        actions.addWidget(b1)
        actions.addWidget(b2)
        actions.addStretch()
        self.explain.add_layout(actions)
        lower.addWidget(self.explain, 2)
        cl.addLayout(lower)
        self.body.addWidget(self.content)
        self.body.addStretch()

        state.session_changed.connect(lambda _s: self.refresh())
        state.phase_changed.connect(lambda _p: self.refresh())
        self.refresh()

    def _open_overlay(self) -> None:
        self.navigate.emit("viewer")
        self.state.notify.emit("info", "Choose “Grad-CAM overlay” in the viewer toolbar.")

    def refresh(self) -> None:
        s = self.state.session
        ready = bool(s and s.quality)
        self.empty.setVisible(not ready)
        self.content.setVisible(ready)
        if not ready:
            busy = self.state.phase is AppPhase.ANALYZING
            self.btn_empty_viewer.setText("Analyzing…" if busy else "Open Retina Viewer")
            self.btn_empty_viewer.setEnabled(not busy)
            return
        mock = s.is_mock or (s.quality and "MOCK" in s.quality.reason)
        self.mock_banner.setVisible(bool(mock))

        q = s.quality
        tone = {QualityStatus.ACCEPTED: ("success", P.success), QualityStatus.WARNING: ("warning", P.warning),
                QualityStatus.REJECTED: ("danger", P.danger)}.get(q.status, ("neutral", P.dim))
        self.q_pill.set(q.status.value.upper(), tone[0])
        self.q_gauge.set_value(q.score, tone[1], "quality score")
        self.q_reason.setText(q.reason or "—")
        self.q_mock.setVisible("MOCK" in q.reason)
        self.reject_banner.setVisible(q.status is QualityStatus.REJECTED)
        if q.status is QualityStatus.REJECTED:
            self.reject_banner.text.setText(f"<b>Image rejected:</b> {q.reason}. The model was not run, so no "
                                            "scores are shown. Please upload a clearer image.")

        pred = s.prediction
        thr_known = bool(pred and any(lp.threshold is not None for lp in pred.labels))
        try:
            ts = datetime.fromisoformat(s.created_at).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            ts = s.created_at
        self.src.set_items([
            ("Source", "MOCK demo data" if s.is_mock else (pred.source.value if pred else "—")),
            ("Model version", pred.model_version if pred else "—"),
            ("Model contract", "Confirmed" if self.state.contract_confirmed else "PENDING (Ahmed)"),
            ("Thresholds", "Provided" if thr_known else "Not provided"),
            ("Session", s.session_id),
            ("Analysed", ts),
        ])

        for w in (self.chart_card, self.table_card, self.cam_card):
            w.setVisible(pred is not None)
        if pred is None:
            return
        rows = [(lp.code, lp.name, lp.score, lp.threshold) for lp in pred.labels]
        self.chart.set_data(rows, s.is_mock)
        self.chart_mock.setVisible(s.is_mock)
        self.thr_note.setText(
            "White markers show per-label thresholds." if thr_known else
            "No thresholds yet — bars show raw scores only and no label is declared positive. "
            "Highest bar is highlighted, which is a ranking, not a diagnosis.")

        self.table.setRowCount(len(pred.labels))
        for r, lp in enumerate(pred.labels):
            above = ("Yes" if lp.predicted else "No") if lp.threshold is not None else "—"
            vals = [lp.code, lp.name, repr(lp.score), "—" if lp.threshold is None else f"{lp.threshold}", above]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c in (2, 3):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, c, it)
        self.table.setFixedHeight(36 + 34 * len(pred.labels))

        cam = s.gradcam
        if cam and cam.overlay_path:
            self.cam_img.setPixmap(QPixmap(cam.overlay_path).scaled(
                116, 116, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            name = next((lp.name for lp in pred.labels if lp.code == cam.target_label), cam.target_label)
            self.cam_info.setText(f"Explained label: <b>{name}</b><br>Layer: {cam.target_layer or '—'}")
        else:
            self.cam_img.clear()
            self.cam_info.setText("Grad-CAM not available for this session.")
        self.cam_mock.setVisible(s.is_mock)
        self.btn_cam_view.setEnabled(bool(cam and cam.overlay_path))
