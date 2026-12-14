"""Settings: Gemini, model/backend connection, voice, audio devices, application."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QSlider, QSpinBox, QWidget,
)

from config.settings import THINKING_LEVELS, InferenceMode, load_settings
from config.theme import P
from core.app_state import AppState
from gui.base_page import Page
from gui.widgets import Card, Pill, button, label

MODEL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9.\-]*$")


def _grid() -> QGridLayout:
    g = QGridLayout()
    g.setHorizontalSpacing(14)
    g.setVerticalSpacing(11)
    g.setColumnStretch(1, 1)
    return g


class SettingsPage(Page):
    key = "settings"
    title = "Settings"
    subtitle = "Connections, voice, audio devices and application preferences"

    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        cols = QHBoxLayout()
        cols.setSpacing(16)
        c1, c2 = QWidget(), QWidget()
        from PySide6.QtWidgets import QVBoxLayout
        l1, l2 = QVBoxLayout(c1), QVBoxLayout(c2)
        for lay in (l1, l2):
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(16)

        # ---------------- Gemini
        gem = Card("Google Gemini", "Conversation engine (google-genai SDK)", "sparkles")
        self.gem_status = Pill("", "neutral")
        gem.add_header_widget(self.gem_status)
        g = _grid()
        g.addWidget(label("API key", "KeyLabel"), 0, 0)
        self.key_info = label("", "ValLabel", wrap=True)
        g.addWidget(self.key_info, 0, 1)
        g.addWidget(label("Model name", "KeyLabel"), 1, 0)
        self.model_name = QLineEdit()
        self.model_name.setPlaceholderText("gemini-3.8-flash")
        # suggestions only: any valid model ID can still be typed (switch back = pick gemini-3.8-flash)
        from PySide6.QtWidgets import QCompleter

        comp = QCompleter(["gemini-3.8-flash", "gemini-3.5-flash-lite"], self.model_name)
        comp.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.model_name.setCompleter(comp)
        g.addWidget(self.model_name, 1, 1)
        g.addWidget(label("Thinking level", "KeyLabel"), 2, 0)
        self.thinking = QComboBox()
        self.thinking.addItems(THINKING_LEVELS)
        g.addWidget(self.thinking, 2, 1)
        g.addWidget(label("Timeout", "KeyLabel"), 3, 0)
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 120)
        self.timeout.setSuffix(" s")
        g.addWidget(self.timeout, 3, 1)
        g.addWidget(label("Max retries", "KeyLabel"), 4, 0)
        self.retries = QSpinBox()
        self.retries.setRange(0, 6)
        g.addWidget(self.retries, 4, 1)
        gem.add_layout(g)
        self.model_error = label("", wrap=True)
        self.model_error.setStyleSheet(f"color: {P.danger}; font-size: 11.5px;")
        self.model_error.hide()
        gem.add(self.model_error)
        gem.add(label("Default <b>gemini-3.8-flash</b> = current stable Flash model in the official Gemini API "
                      "docs (checked 2026-12-06). Gemini 3 models use <b>thinking level</b>; "
                      "temperature/top-p/top-k are not sent.", "Dim", wrap=True))
        r = QHBoxLayout()
        self.btn_test = button("Test connection", "plug",
                               tooltip="Sends one tiny real request to Gemini with the applied settings")
        self.btn_test.setEnabled(False)
        r.addWidget(self.btn_test)
        self.test_result = label("", "Dim", wrap=True)
        r.addWidget(self.test_result, 1)
        gem.add_layout(r)
        self.btn_test.clicked.connect(self.test_connection)
        state.gemini_status_changed.connect(lambda _r: self._show_gemini_status())
        l1.addWidget(gem)

        # ---------------- Model & backend
        mb = Card("Model & backend", "Source of prediction results", "layers")
        self.contract_pill = Pill("", "warning")
        mb.add_header_widget(self.contract_pill)
        g = _grid()
        g.addWidget(label("Inference source", "KeyLabel"), 0, 0)
        self.mode = QComboBox()
        self.mode.addItem("Mock data (demo)", InferenceMode.MOCK.value)
        self.mode.addItem("Local model file — needs Ahmed’s model (Phase 3)", InferenceMode.LOCAL.value)
        self.mode.addItem("Team backend API — needs Mariam’s API (Phase 3/7)", InferenceMode.BACKEND.value)
        for i in (1, 2):
            self.mode.model().item(i).setEnabled(False)
        g.addWidget(self.mode, 0, 1)
        g.addWidget(label("Model file", "KeyLabel"), 1, 0)
        self.model_path = label("", "Mono", wrap=True)
        g.addWidget(self.model_path, 1, 1)
        g.addWidget(label("Model contract", "KeyLabel"), 2, 0)
        self.contract_info = label("", "ValLabel", wrap=True)
        g.addWidget(self.contract_info, 2, 1)
        g.addWidget(label("Backend URL", "KeyLabel"), 3, 0)
        self.backend = QLineEdit()
        self.backend.setPlaceholderText("Waiting for Mariam’s API documentation")
        g.addWidget(self.backend, 3, 1)
        mb.add_layout(g)
        self.backend_error = label("", wrap=True)
        self.backend_error.setStyleSheet(f"color: {P.danger}; font-size: 11.5px;")
        self.backend_error.hide()
        mb.add(self.backend_error)
        l1.addWidget(mb)
        l1.addStretch()

        # ---------------- Voice
        vo = Card("Voice", "Speech-to-text and text-to-speech", "volume")
        vo.add_header_widget(Pill("Engines in Phase 4", "violet"))
        g = _grid()
        g.addWidget(label("STT engine", "KeyLabel"), 0, 0)
        g.addWidget(label("faster-whisper (local, offline)", "ValLabel"), 0, 1)
        g.addWidget(label("STT model size", "KeyLabel"), 1, 0)
        self.stt_size = QComboBox()
        self.stt_size.addItems(["tiny", "base", "small", "medium"])
        g.addWidget(self.stt_size, 1, 1)
        g.addWidget(label("Spoken language", "KeyLabel"), 2, 0)
        self.stt_lang = QComboBox()
        for code, name in (("auto", "Auto-detect"), ("ar", "Arabic"), ("en", "English")):
            self.stt_lang.addItem(name, code)
        g.addWidget(self.stt_lang, 2, 1)
        g.addWidget(label("TTS voice", "KeyLabel"), 3, 0)
        self.tts_voice = QComboBox()
        g.addWidget(self.tts_voice, 3, 1)
        g.addWidget(label("Speech rate", "KeyLabel"), 4, 0)
        self.rate = QSlider(Qt.Orientation.Horizontal)
        self.rate.setRange(-50, 50)
        g.addWidget(self.rate, 4, 1)
        vo.add_layout(g)
        self.voice_note = label("", "Dim", wrap=True)
        vo.add(self.voice_note)
        l2.addWidget(vo)

        # ---------------- Audio devices
        au = Card("Audio devices", None, "mic")
        g = _grid()
        g.addWidget(label("Microphone", "KeyLabel"), 0, 0)
        self.mic = QComboBox()
        g.addWidget(self.mic, 0, 1)
        g.addWidget(label("Speaker", "KeyLabel"), 1, 0)
        self.spk = QComboBox()
        g.addWidget(self.spk, 1, 1)
        au.add_layout(g)
        rr = QHBoxLayout()
        self.btn_refresh_dev = button("Refresh devices", "refresh")
        self.btn_refresh_dev.clicked.connect(self.refresh_devices)
        rr.addWidget(self.btn_refresh_dev)
        rr.addStretch()
        au.add_layout(rr)
        l2.addWidget(au)

        # ---------------- Application
        ap = Card("Application", None, "palette")
        g = _grid()
        g.addWidget(label("Theme", "KeyLabel"), 0, 0)
        self.theme = QComboBox()
        self.theme.addItems(["Dark Navy · Cyan (default)"])
        g.addWidget(self.theme, 0, 1)
        self.reduce_motion = QCheckBox("Reduce motion (stop animations and transitions)")
        g.addWidget(self.reduce_motion, 1, 0, 1, 2)
        g.addWidget(label("Sessions folder", "KeyLabel"), 2, 0)
        self.sessions = label("", "Mono", wrap=True)
        g.addWidget(self.sessions, 2, 1)
        ap.add_layout(g)
        l2.addWidget(ap)
        l2.addStretch()

        cols.addWidget(c1, 1)
        cols.addWidget(c2, 1)
        self.body.addLayout(cols)

        foot = QHBoxLayout()
        foot.addWidget(label("Changes apply to this run. The API key is read from .env only and is never shown "
                             "or saved by the app.", "Dim"))
        foot.addStretch()
        self.btn_reset = button("Reset to .env values", "refresh")
        self.btn_apply = button("Apply changes", "check", "Primary")
        foot.addWidget(self.btn_reset)
        foot.addWidget(self.btn_apply)
        self.body.addLayout(foot)
        self.body.addStretch()

        self.btn_apply.clicked.connect(self.apply)
        self.btn_reset.clicked.connect(self.reset)
        self.load_from_state()
        self.refresh_devices()

    # ------------------------------------------------------------- data --
    def load_from_state(self) -> None:
        s = self.state.settings
        self.gem_status.set("Key configured" if s.gemini_configured else "Not configured",
                            "success" if s.gemini_configured else "warning")
        self.key_info.setText("Found in environment (hidden)" if s.gemini_configured else
                              "Missing — add GEMINI_API_KEY to the .env file")
        self._show_gemini_status()
        self.model_name.setText(s.gemini_model)
        self.thinking.setCurrentText(s.gemini_thinking_level)
        self.timeout.setValue(s.gemini_timeout_s)
        self.retries.setValue(s.gemini_max_retries)
        self.mode.setCurrentIndex(max(0, self.mode.findData(s.inference_mode.value)))
        self.model_path.setText(str(s.model_path) if s.model_path else "Not provided yet")
        c = self.state.contract
        pending = sorted({*c.get("input", {}).get("_pending", []), *c.get("output", {}).get("_pending", [])})
        if self.state.contract_confirmed:
            self.contract_pill.set("Contract confirmed", "success")
            self.contract_info.setText("Confirmed by Ahmed")
        else:
            self.contract_pill.set("Contract PENDING", "warning")
            self.contract_info.setText("Awaiting Ahmed’s confirmation: " + ", ".join(pending))
        self.backend.setText(s.backend_base_url)
        self.stt_size.setCurrentText(s.stt_model_size)
        self.stt_lang.setCurrentIndex(max(0, self.stt_lang.findData(s.stt_language)))
        self.reduce_motion.setChecked(s.reduce_motion)
        self.sessions.setText(str(s.sessions_dir))
        self.model_error.hide()
        self.backend_error.hide()

    def refresh_devices(self) -> None:
        self.mic.clear()
        self.spk.clear()
        try:
            from PySide6.QtMultimedia import QMediaDevices
            ins, outs = QMediaDevices.audioInputs(), QMediaDevices.audioOutputs()
        except Exception:  # multimedia backend unavailable
            ins, outs = [], []
        for d in ins:
            self.mic.addItem(d.description())
        for d in outs:
            self.spk.addItem(d.description())
        if not ins:
            self.mic.addItem("No microphone detected")
        if not outs:
            self.spk.addItem("No speaker detected")
        self.mic.setEnabled(bool(ins))
        self.spk.setEnabled(bool(outs))

        self.tts_voice.clear()
        voices = []
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            if QTextToSpeech.availableEngines():
                voices = [f"{v.name()} · {v.locale().name()}" for v in QTextToSpeech().availableVoices()]
        except Exception:
            voices = []
        if voices:
            self.tts_voice.addItems(voices)
            has_ar = any("· ar" in v for v in voices)
            self.voice_note.setText("" if has_ar else "No Arabic voice found. Windows: Settings › Time & language › "
                                                      "Speech › Add voices › Arabic.")
        else:
            self.tts_voice.addItem("No system voices detected")
            self.voice_note.setText("No text-to-speech voices found on this computer.")
        self.tts_voice.setEnabled(bool(voices))

    # ------------------------------------------------------------ Gemini --
    def _show_gemini_status(self) -> None:
        s, last = self.state.settings, self.state.gemini_last
        testing = getattr(self, "_testing", False)
        self.btn_test.setEnabled(s.gemini_configured and not testing)
        if not s.gemini_configured:
            self.gem_status.set("Not configured", "warning")
            self.test_result.setText("Add GEMINI_API_KEY to .env, then restart the app.")
        elif testing:
            self.gem_status.set("Testing…", "info")
        elif last is None:
            self.gem_status.set("Key configured · not verified", "info")
            self.test_result.setText("Press Test connection to send one real request.")
        elif last.ok:
            self.gem_status.set("Connected", "success")
            self.test_result.setText(f"Real request OK · {last.model} · {last.latency_ms} ms")
        else:
            self.gem_status.set("Connection failed", "danger")
            self.test_result.setText(last.message)

    def test_connection(self) -> None:
        if not self.state.settings.gemini_configured or getattr(self, "_testing", False):
            return
        self._testing = True
        self.test_result.setText(f"Sending a test request to {self.state.settings.gemini_model}…")
        self._show_gemini_status()

        def done(result) -> None:  # noqa: ANN001
            self._testing = False
            self.state.set_gemini_result(result)  # also refreshes this card, the Assistant page and the sidebar
            self.state.notify.emit("success" if result.ok else "error",
                                   f"Gemini connected · {result.model} · {result.latency_ms} ms" if result.ok
                                   else f"Gemini test failed: {result.message}")

        def failed(msg: str) -> None:
            self._testing = False
            self._show_gemini_status()
            self.state.notify.emit("error", "Gemini test failed (internal error).")

        from core.workers import run_in_background

        run_in_background(self.state.assistant_engine.test_connection, self.state.settings,
                          on_done=done, on_error=failed)

    def validate(self) -> bool:
        ok = True
        name = self.model_name.text().strip()
        if not MODEL_NAME_RE.match(name):
            self.model_error.setText("Model name must be a Gemini model ID such as gemini-3.8-flash "
                                     "(lowercase letters, digits, dots and dashes).")
            self.model_error.show()
            ok = False
        else:
            self.model_error.hide()
        url = self.backend.text().strip()
        if url and not re.match(r"^https?://[^\s/$.?#].[^\s]*$", url):
            self.backend_error.setText("Backend URL must start with http:// or https://")
            self.backend_error.show()
            ok = False
        else:
            self.backend_error.hide()
        return ok

    def apply(self) -> bool:
        if not self.validate():
            self.state.notify.emit("error", "Some settings are invalid — please check the highlighted fields.")
            return False
        self.state.update_settings(
            gemini_model=self.model_name.text().strip(),
            gemini_thinking_level=self.thinking.currentText(),
            gemini_timeout_s=self.timeout.value(),
            gemini_max_retries=self.retries.value(),
            backend_base_url=self.backend.text().strip(),
            stt_model_size=self.stt_size.currentText(),
            stt_language=self.stt_lang.currentData(),
            reduce_motion=self.reduce_motion.isChecked(),
        )
        self.state.notify.emit("success", "Settings applied.")
        return True

    def reset(self) -> None:
        fresh = load_settings()
        self.state.update_settings(**{f: getattr(fresh, f) for f in (
            "gemini_model", "gemini_thinking_level", "gemini_timeout_s", "gemini_max_retries",
            "backend_base_url", "stt_model_size", "stt_language", "reduce_motion")})
        self.load_from_state()
        self.state.notify.emit("info", "Settings reset to the .env values.")
