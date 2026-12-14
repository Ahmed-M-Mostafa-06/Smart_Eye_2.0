"""Main window: sidebar + header + animated page stack + disclaimer footer."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QMainWindow, QStackedWidget, QVBoxLayout, QWidget

from config.settings import MEDICAL_DISCLAIMER
from config.theme import P
from core.app_state import AppState, AssistantState
from gui.assistant_view import AssistantPage
from gui.base_page import Page
from gui.dashboard import DashboardPage
from gui.hologram_view import HologramPage
from gui.reports_view import ReportsPage
from gui.results_view import ResultsPage
from gui.retina_viewer import RetinaViewerPage
from gui.settings_view import SettingsPage
from gui.sidebar import NAV_ITEMS, Sidebar
from gui.widgets import MockBadge, Pill, ToastManager, fade_in, icon_label, label


class MainWindow(QMainWindow):
    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self.setWindowTitle("SMART EYE 2.0")
        self.setMinimumSize(1200, 760)
        self.resize(1440, 900)

        root = QWidget()
        root.setObjectName("Root")
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.sidebar = Sidebar()
        rl.addWidget(self.sidebar)

        content = QWidget()
        content.setObjectName("Content")
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        header = QFrame()
        header.setObjectName("Header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(28, 18, 24, 16)
        tb = QVBoxLayout()
        tb.setSpacing(2)
        self.page_title = label("", "PageTitle")
        self.page_subtitle = label("", "PageSubtitle")
        tb.addWidget(self.page_title)
        tb.addWidget(self.page_subtitle)
        hl.addLayout(tb, 1)
        self.mock_badge = MockBadge("MOCK DATA MODE")
        self.session_pill = Pill("No session", "neutral")
        self.assistant_pill = Pill("Assistant idle", "info")
        for w in (self.mock_badge, self.session_pill, self.assistant_pill):
            hl.addWidget(w)
        cl.addWidget(header)

        self.stack = QStackedWidget()
        cl.addWidget(self.stack, 1)

        foot = QFrame()
        foot.setObjectName("Disclaimer")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(28, 7, 24, 7)
        fl.addWidget(icon_label("info", P.dim, 13))
        fl.addWidget(label(MEDICAL_DISCLAIMER, "DisclaimerText"), 1)
        cl.addWidget(foot)
        rl.addWidget(content, 1)
        self.setCentralWidget(root)

        self.pages: dict[str, Page] = {}
        for cls in (DashboardPage, RetinaViewerPage, ResultsPage, AssistantPage, ReportsPage, HologramPage,
                    SettingsPage):
            page = cls(state)
            page.navigate.connect(self.go)
            self.pages[cls.key] = page
            self.stack.addWidget(page)
        self.pages["hologram"].status_changed.connect(self.pages["dashboard"].set_hologram_status)
        self.pages["hologram"].sync()

        self.toasts = ToastManager(self)
        state.notify.connect(self.toasts.show)
        self.sidebar.navigate.connect(self.go)
        state.session_changed.connect(lambda _s: self._refresh_header())
        state.phase_changed.connect(lambda _p: self._refresh_header())
        state.assistant_state_changed.connect(lambda _s: self._refresh_header())
        state.gemini_status_changed.connect(lambda _r: self._refresh_header())
        state.settings_changed.connect(self._on_settings)

        for i, (key, *_rest) in enumerate(NAV_ITEMS):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda k=key: self.go(k))
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.pages["viewer"].upload)

        self._anim = None
        self.current = ""
        self.go("dashboard")
        self._on_settings(state.settings)

    # -------------------------------------------------------- navigation --
    def go(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.sidebar.set_active(key)
        if key == self.current:
            return
        self.current = key
        self.stack.setCurrentWidget(page)
        self.page_title.setText(page.title)
        self.page_subtitle.setText(page.subtitle)
        page.on_show()
        if not self.state.settings.reduce_motion:
            self._anim = fade_in(page, 200)

    def _on_settings(self, s) -> None:  # noqa: ANN001
        animate = not s.reduce_motion
        self.pages["assistant"].orb.set_animated(animate)
        self.pages["hologram"].set_animated(animate)
        self._refresh_header()

    def _refresh_header(self) -> None:
        st, s = self.state, self.state.session
        self.mock_badge.setVisible(st.uses_mock)
        self.session_pill.set(s.session_id if s and s.image_path else "No session", "info" if s else "neutral")
        a = st.assistant_state
        tone = {AssistantState.LISTENING: "success", AssistantState.PROCESSING: "violet",
                AssistantState.SPEAKING: "info", AssistantState.ERROR: "danger"}.get(a, "neutral")
        self.assistant_pill.set(f"Assistant {a.value}", tone)
        sb = self.sidebar
        sb.inference_pill.set("Inference: Mock" if st.uses_mock else f"Inference: {st.service.display_name}",
                              "mock" if st.uses_mock else "success")
        if not st.settings.gemini_configured:
            sb.gemini_pill.set("Gemini: not set", "neutral")
        elif st.gemini_last is None:
            sb.gemini_pill.set("Gemini: key set", "info")
        elif st.gemini_last.ok:
            sb.gemini_pill.set("Gemini: connected", "success")
        else:
            sb.gemini_pill.set("Gemini: unavailable", "warning")
        sb.assistant_pill.set(f"Assistant: {a.value.capitalize()}", tone if tone != "neutral" else "info")

    def closeEvent(self, e) -> None:  # noqa: ANN001
        self.pages["hologram"].shutdown()
        super().closeEvent(e)

    def resizeEvent(self, e) -> None:  # noqa: ANN001
        super().resizeEvent(e)
        self.toasts._relayout()
