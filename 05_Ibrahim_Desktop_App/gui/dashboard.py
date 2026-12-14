"""Dashboard: system status, current session, quick actions, recent analyses."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget,
)

from config.theme import P, rgba
from core.app_state import AppPhase, AppState
from gui.base_page import Page
from gui.widgets import Card, EmptyState, MockBadge, Pill, Stepper, button, divider, label
from integration.mock_service import ensure_demo_image
from integration.schemas import QualityStatus

STEPS = ["Upload", "Quality", "Model", "Grad-CAM", "Assistant", "Report"]


class StatCard(Card):
    def __init__(self, title: str, icon_name: str) -> None:
        super().__init__(title, None, icon_name, padding=16, spacing=8)
        self.value = label("—", "ValueSmall")
        self.detail = label("", "Dim", wrap=True)
        self.pill = Pill("", "neutral")
        self.add(self.value)
        self.add(self.detail)
        row = QHBoxLayout()
        row.addWidget(self.pill)
        row.addStretch()
        self.add_layout(row)

    def set(self, value: str, detail: str, pill: str, tone: str) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.pill.set(pill, tone)


class DashboardPage(Page):
    key = "dashboard"
    title = "Dashboard"
    subtitle = "Overview of the current screening session and system status"
    request_upload = Signal()

    def __init__(self, state: AppState) -> None:
        super().__init__(state)

        # ---- hero
        hero = Card(padding=24)
        hero.setMinimumHeight(268)
        hero.setStyleSheet(
            f"#Card {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {rgba(P.cyan, 0.16)},"
            f" stop:0.55 {rgba(P.surface2, 0.85)}, stop:1 {rgba(P.surface, 0.85)});"
            f" border: 1px solid {rgba(P.cyan, 0.25)}; border-radius: 18px; }}"
        )
        top = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(6)
        eyebrow = label("EDUCATIONAL SCREENING PROTOTYPE", "NavSection")
        eyebrow.setStyleSheet(f"padding: 0; color: {P.cyan};")
        left.addWidget(eyebrow)
        h = label("Retinal fundus analysis workspace")
        h.setStyleSheet("font-size: 24px; font-weight: 700;")
        left.addWidget(h)
        sub = label("Upload a fundus image, check its quality, run the SMART EYE model, review Grad-CAM, "
                    "then talk to the assistant or export a report.", "Muted", wrap=True)
        sub.setMaximumWidth(620)
        left.addWidget(sub)
        left.addSpacing(10)
        btns = QHBoxLayout()
        self.btn_upload = button("Upload retinal image", "upload", "Primary")
        self.btn_demo = button("Load demo image", "image", tooltip="Synthetic image — not a real patient")
        self.btn_upload.clicked.connect(self._upload)
        self.btn_demo.clicked.connect(self._demo)
        btns.addWidget(self.btn_upload)
        btns.addWidget(self.btn_demo)
        btns.addStretch()
        left.addLayout(btns)
        top.addLayout(left, 1)
        hero.add_layout(top)
        hero.add(divider())
        self.stepper = Stepper(STEPS)
        hero.add(self.stepper)
        self.body.addWidget(hero)

        # ---- status row
        row = QHBoxLayout()
        row.setSpacing(16)
        self.st_app = StatCard("Application", "cpu")
        self.st_model = StatCard("Model & inference", "layers")
        self.st_gemini = StatCard("Gemini assistant", "sparkles")
        self.st_holo = StatCard("Hologram", "hologram")
        for c in (self.st_app, self.st_model, self.st_gemini, self.st_holo):
            row.addWidget(c, 1)
        self.body.addLayout(row)

        # ---- session + quick actions
        mid = QHBoxLayout()
        mid.setSpacing(16)
        self.session_card = Card("Current analysis session", "One image = one isolated session", "eye")
        self.session_mock = MockBadge()
        self.session_card.add_header_widget(self.session_mock)
        self._session_body = QWidget()
        self._session_lay = QHBoxLayout(self._session_body)
        self._session_lay.setContentsMargins(0, 0, 0, 0)
        self._session_lay.setSpacing(18)
        self.thumb = QLabel()
        self.thumb.setFixedSize(150, 150)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setStyleSheet(f"background: {P.bg0}; border: 1px solid {P.border}; border-radius: 12px;")
        self._session_lay.addWidget(self.thumb)
        info = QVBoxLayout()
        info.setSpacing(6)
        self.s_id = label("", "ValueSmall")
        self.s_file = label("", "Muted")
        self.s_pills = QHBoxLayout()
        self.s_quality = Pill("", "neutral")
        self.s_phase = Pill("", "info")
        self.s_pills.addWidget(self.s_phase)
        self.s_pills.addWidget(self.s_quality)
        self.s_pills.addStretch()
        self.s_top = label("", wrap=True)
        self.s_top.setStyleSheet("font-size: 12.5px;")
        info.addWidget(self.s_id)
        info.addWidget(self.s_file)
        info.addLayout(self.s_pills)
        info.addWidget(self.s_top)
        info.addStretch()
        sb = QHBoxLayout()
        self.btn_open_results = button("View results", "results")
        self.btn_open_results.clicked.connect(lambda: self.navigate.emit("results"))
        self.btn_run = button("Run analysis", "play", "Primary")
        self.btn_run.clicked.connect(self.state.run_analysis)
        sb.addWidget(self.btn_run)
        sb.addWidget(self.btn_open_results)
        sb.addStretch()
        info.addLayout(sb)
        self._session_lay.addLayout(info, 1)
        self.session_empty = EmptyState("image", "No active session",
                                        "Upload a retinal fundus image or load the synthetic demo image to start.")
        self.session_card.add(self._session_body)
        self.session_card.add(self.session_empty)
        mid.addWidget(self.session_card, 3)

        qa = Card("Quick actions", None, "sparkles")
        grid = QGridLayout()
        grid.setSpacing(10)
        actions = [
            ("Open Retina Viewer", "eye", "viewer"),
            ("Analysis Results", "results", "results"),
            ("Ask the Assistant", "assistant", "assistant"),
            ("Generate Report", "report", "reports"),
            ("Hologram Studio", "hologram", "hologram"),
            ("Settings", "settings", "settings"),
        ]
        self.quick_buttons: dict[str, object] = {}
        for i, (text, ic, target) in enumerate(actions):
            b = button(text, ic, "QuickAction", icon_color=P.cyan)
            b.clicked.connect(lambda _=False, t=target: self.navigate.emit(t))
            grid.addWidget(b, i // 2, i % 2)
            self.quick_buttons[target] = b
        qa.add_layout(grid)
        mid.addWidget(qa, 2)
        self.body.addLayout(mid)

        # ---- recent
        self.recent = Card("Recent analyses", "This run only — sessions are not persisted yet", "clock")
        self.recent_list = QListWidget()
        self.recent_list.setMinimumHeight(110)
        self.recent_list.itemClicked.connect(self._open_recent)
        self.recent_empty = label("No analyses yet in this run.", "Dim")
        self.recent.add(self.recent_list)
        self.recent.add(self.recent_empty)
        self.body.addWidget(self.recent)
        self.body.addStretch()

        state.session_changed.connect(lambda _s: self.refresh())
        state.phase_changed.connect(lambda _p: self.refresh())
        state.settings_changed.connect(lambda _s: self.refresh())
        state.assistant_state_changed.connect(lambda _s: self.refresh())
        state.gemini_status_changed.connect(lambda _r: self.refresh())
        self.hologram_status = ("Retina", "Desktop preview")
        self.refresh()

    # ------------------------------------------------------------ actions --
    def _upload(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select retinal fundus image", "",
                                              "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if path and self.state.load_image(path):
            self.navigate.emit("viewer")

    def _demo(self) -> None:
        if self.state.load_image(ensure_demo_image()):
            self.navigate.emit("viewer")

    def _open_recent(self, item: QListWidgetItem) -> None:
        self.state.select_history(item.data(Qt.ItemDataRole.UserRole))
        self.navigate.emit("results")

    def set_hologram_status(self, scene: str, mode: str) -> None:
        self.hologram_status = (scene, mode)
        self.refresh()

    # ------------------------------------------------------------ refresh --
    def refresh(self) -> None:
        st, s = self.state, self.state.session
        self.st_app.set("Running", "PySide6 desktop · background workers", "GUI ready", "success")
        contract = "confirmed" if st.contract_confirmed else "PENDING (Ahmed)"
        if st.uses_mock:
            self.st_model.set("Mock data", f"Trained model not loaded · contract {contract}", "MOCK", "mock")
        else:
            self.st_model.set(st.service.display_name, f"Contract {contract}", "Connected", "success")
        if st.settings.gemini_configured:
            from ai.assistant_engine import gemini_badge

            text, tone = gemini_badge(st.settings, st.gemini_last)
            self.st_gemini.set(st.settings.gemini_model, "API key found in environment (hidden)",
                               text.replace("Gemini ", "", 1).replace(" — demo fallback", ""), tone)
        else:
            self.st_gemini.set(st.settings.gemini_model, "No GEMINI_API_KEY in .env", "Not configured", "warning")
        self.st_gemini.detail.setText(self.st_gemini.detail.text() + f" · assistant {st.assistant_state.value}")
        connected = self.hologram_status[1].startswith("Tablet connected")
        self.st_holo.set(self.hologram_status[0], self.hologram_status[1], "Pepper's Ghost box · H1",
                         "success" if connected else "violet")

        # stepper
        states = ["todo"] * 6
        if s and s.image_path:
            states[0] = "done"
            if st.phase is AppPhase.ANALYZING:
                states[1] = "active"
            if s.quality:
                states[1] = "mock" if s.is_mock else "done"
            if s.prediction:
                states[2] = "mock" if s.is_mock else "done"
            if s.gradcam:
                states[3] = "mock" if s.is_mock else "done"
            if any(t.role == "user" for t in s.conversation):
                states[4] = "done"
            if s.prediction and states[4] == "todo":
                states[4] = "active"
        self.stepper.set_states(states)

        has = s is not None and s.image_path is not None
        self._session_body.setVisible(has)
        self.session_empty.setVisible(not has)
        self.session_mock.setVisible(bool(s and s.is_mock))
        if has:
            px = QPixmap(s.image_path)
            self.thumb.setPixmap(px.scaled(146, 146, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))
            self.s_id.setText(s.session_id)
            self.s_file.setText(f"{s.image_info.get('file_name')} · {s.image_info.get('width')}×"
                                f"{s.image_info.get('height')} px")
            phase_txt = {AppPhase.IMAGE_LOADED: ("Image loaded", "info"),
                         AppPhase.ANALYZING: ("Analyzing…", "violet"),
                         AppPhase.RESULTS_READY: ("Results ready", "success"),
                         AppPhase.ERROR: ("Error", "danger")}.get(st.phase, ("Idle", "neutral"))
            self.s_phase.set(*phase_txt)
            if s.quality:
                tone = {QualityStatus.ACCEPTED: "success", QualityStatus.WARNING: "warning",
                        QualityStatus.REJECTED: "danger"}.get(s.quality.status, "neutral")
                self.s_quality.set(f"Quality: {s.quality.status.value}", tone)
                self.s_quality.show()
            else:
                self.s_quality.hide()
            if s.prediction:
                top = sorted(s.prediction.labels, key=lambda lp: lp.score, reverse=True)[:3]
                txt = "  ·  ".join(f"<b>{lp.name}</b> {lp.score:.4f}" for lp in top)
                self.s_top.setText(f"<span style='color:{P.dim}'>Highest raw scores:</span><br>{txt}")
            else:
                self.s_top.setText(f"<span style='color:{P.dim}'>Run the analysis to see model scores.</span>")
            self.btn_run.setEnabled(st.phase is not AppPhase.ANALYZING)
            self.btn_run.setText("Analyzing…" if st.phase is AppPhase.ANALYZING else
                                 ("Re-run analysis" if s.prediction else "Run analysis"))
            self.btn_open_results.setEnabled(s.prediction is not None)

        self.recent_list.clear()
        for h in st.history:
            top = max(h.prediction.labels, key=lambda lp: lp.score) if h.prediction else None
            txt = f"{h.session_id}   ·   {h.image_info.get('file_name', '-')}"
            if top:
                txt += f"   ·   top: {top.code} {top.score:.4f}"
            if h.is_mock:
                txt += "   ·   MOCK"
            it = QListWidgetItem(txt)
            it.setData(Qt.ItemDataRole.UserRole, h.session_id)
            self.recent_list.addItem(it)
        self.recent_list.setVisible(bool(st.history))
        self.recent_empty.setVisible(not st.history)
