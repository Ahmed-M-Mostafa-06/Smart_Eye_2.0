"""AI Assistant: animated orb, state indicators, chat history, text + mic input.

Answers come from Google Gemini (ai/gemini_client.py) when the key works; otherwise from the
clearly-labelled demo responder. Every bubble says which one answered.
"""

from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from config.theme import P, rgba
from core.app_state import AppState, AssistantState
from gui import icons, webengine
from gui.base_page import Page
from gui.widgets import AssistantOrb, Card, KeyValueGrid, Pill, button, label
from ai.assistant_engine import SOURCE_DEMO, SOURCE_GEMINI, AssistantReply, gemini_badge, history_for_gemini
from ai.gemini_client import GeminiStatus
from core.workers import run_in_background
from assistant import speech_input
from integration.mock_service import DEMO_PREFIX

MIN_THINKING_MS = 600  # keep the Thinking animation visible even for instant (demo) answers

STATE_TEXT = {
    AssistantState.IDLE: ("Idle", "Ready. Type a question or press the microphone."),
    AssistantState.LISTENING: ("Listening", "Capturing your voice…"),
    AssistantState.PROCESSING: ("Thinking", "Preparing an answer from this session’s results…"),
    AssistantState.SPEAKING: ("Speaking", "Reading the answer aloud…"),
    AssistantState.ERROR: ("Error", "Something went wrong. Text input is still available."),
}
STATE_TONE = {
    AssistantState.IDLE: "info", AssistantState.LISTENING: "success", AssistantState.PROCESSING: "violet",
    AssistantState.SPEAKING: "info", AssistantState.ERROR: "danger",
}
SUGGESTIONS = [  # (chip text, full question)
    ("Highest score?", "What is the highest score in my result?"),
    ("What is a score?", "What does a prediction score mean?"),
    ("Explain Grad-CAM", "Explain the Grad-CAM heatmap"),
    ("How to use the app?", "How do I use the app?"),
]


class Bubble(QFrame):
    def __init__(self, role: str, text: str, ts: str, source: str = "", note: str = "") -> None:
        super().__init__()
        user = role == "user"
        demo = text.startswith(DEMO_PREFIX)
        self.source = SOURCE_DEMO if demo else source
        body = text[len(DEMO_PREFIX):] if demo else text
        bg = rgba(P.cyan, 0.14) if user else rgba(P.surface2, 0.95)
        border = rgba(P.cyan, 0.35) if user else P.border
        self.setStyleSheet(f"QFrame#Bubble {{ background: {bg}; border: 1px solid {border}; border-radius: 14px; }}"
                           " QLabel { background: transparent; border: none; }")
        self.setObjectName("Bubble")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(4)
        head = QHBoxLayout()
        who = label("You" if user else "SMART EYE Assistant", "Dim")
        who.setStyleSheet(f"color: {P.cyan if not user else P.muted}; font-size: 11px; font-weight: 600;")
        head.addWidget(who)
        if demo:
            why = "Gemini not connected" if note in ("", "no API key") else f"Gemini unavailable: {note}"
            head.addWidget(Pill(f"DEMO REPLY · {why}", "mock", dot=False))
        elif not user and source == SOURCE_GEMINI:
            head.addWidget(Pill(f"GEMINI · {note}" if note else "GEMINI", "success", dot=False))
        head.addStretch()
        head.addWidget(label(ts, "Dim"))
        lay.addLayout(head)
        self.text = label(body, wrap=True)
        self.text.setStyleSheet("font-size: 13px;")
        self.text.setMinimumWidth(min(520, max(220, 7 * len(body) // 3)))
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.full_text = body
        lay.addWidget(self.text)
        self.setMaximumWidth(640)


class AssistantPage(Page):
    key = "assistant"
    title = "AI Assistant"
    subtitle = "Ask about the current session — the assistant explains, it never diagnoses"

    def __init__(self, state: AppState) -> None:
        super().__init__(state, scroll=False)
        root = QHBoxLayout()
        root.setSpacing(16)

        # ---------------- left column
        left = QVBoxLayout()
        left.setSpacing(16)
        orb_card = Card(padding=18)
        self.orb = AssistantOrb(200)   # kept as fallback when the embedded browser is unavailable
        self.link = getattr(state, "hologram_link", None)
        self.avatar_view = None
        if webengine.available() and self.link is not None:
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView

            self.avatar_view = QWebEngineView()
            self.avatar_view.page().setBackgroundColor(Qt.GlobalColor.black)
            self.avatar_view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            self.avatar_view.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
            self.avatar_view.setMinimumHeight(340)
            self.avatar_view.setStyleSheet("border-radius: 12px;")
            orb_card.add(self.avatar_view)
            self.orb.hide()
            self.link.server_state_changed.connect(lambda ok, _m: ok and self._load_avatar())
            self.link.speech_event.connect(self._on_speech_event)
            QTimer.singleShot(0, self._load_avatar)
        else:
            orb_card.add(self.orb)
        self.state_title = label("Idle", "Value")
        self.state_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_desc = label("", "Muted", wrap=True)
        self.state_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        orb_card.add(self.state_title)
        orb_card.add(self.state_desc)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        self.state_chips: dict[AssistantState, QPushButton] = {}
        for st in AssistantState:
            b = QPushButton(STATE_TEXT[st][0])
            b.setObjectName("Segment")
            b.setStyleSheet("padding: 5px 4px; font-size: 11px;")
            b.setCheckable(True)
            b.setToolTip("Preview this state’s animation")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=st: self.preview_state(s))
            chips.addWidget(b)
            self.state_chips[st] = b
        cw = QFrame()
        cw.setObjectName("SegmentBar")
        cw.setLayout(chips)
        chips.setContentsMargins(3, 3, 3, 3)
        orb_card.add(cw)
        left.addWidget(orb_card)

        ctx = Card("What the assistant can see", "Only this session — no image pixels, no file paths", "layers")
        self.ctx = KeyValueGrid()
        ctx.add(self.ctx)
        left.addWidget(ctx)
        left.addStretch()
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(380)
        root.addWidget(lw)

        # ---------------- chat column
        chat = Card(padding=0, spacing=0)
        head = QHBoxLayout()
        head.setContentsMargins(18, 14, 14, 12)
        ht = QVBoxLayout()
        ht.setSpacing(2)
        ht.addWidget(label("Conversation", "CardTitle"))
        self.engine_label = label("", "CardSubtitle")
        ht.addWidget(self.engine_label)
        head.addLayout(ht, 1)
        self.engine_pill = Pill("", "mock")
        head.addWidget(self.engine_pill)
        self.btn_stop = button("Stop speaking", "stop", tooltip="Stop the current spoken answer")
        self.btn_clear = button("Clear", "trash", "Danger", "Clear this session’s conversation")
        head.addWidget(self.btn_stop)
        head.addWidget(self.btn_clear)
        chat.body.addLayout(head)
        sep = QFrame()
        sep.setObjectName("Divider")
        chat.body.addWidget(sep)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        self.msgs = QVBoxLayout(holder)
        self.msgs.setContentsMargins(18, 16, 18, 16)
        self.msgs.setSpacing(12)
        self.msgs.addStretch()
        self.scroll.setWidget(holder)
        chat.body.addWidget(self.scroll, 1)

        self.suggest_row = QHBoxLayout()
        self.suggest_row.setContentsMargins(18, 0, 18, 8)
        self.suggest_buttons: list[QPushButton] = []
        self.suggest_row.addWidget(label("Try:", "Dim"))
        for chip, s in SUGGESTIONS:
            b = button(chip, "sparkles", "Ghost")
            b.setToolTip(s)
            b.setStyleSheet(f"QPushButton {{ border: 1px solid {P.border}; border-radius: 14px; padding: 5px 12px;"
                            f" font-size: 11.5px; }}")
            b.clicked.connect(lambda _=False, q=s: self.send(q))
            self.suggest_row.addWidget(b)
            self.suggest_buttons.append(b)
        self.suggest_row.addStretch()
        chat.body.addLayout(self.suggest_row)

        inp = QHBoxLayout()
        inp.setContentsMargins(18, 4, 18, 18)
        inp.setSpacing(10)
        self.btn_mic = QPushButton()
        self.btn_mic.setObjectName("MicButton")
        self.btn_mic.setCheckable(True)
        self.btn_mic.setIcon(icons.icon("mic", "#04212B", "#FFFFFF", 20))
        self.btn_mic.setToolTip("Press, speak (English or Arabic), press again to send — recognised offline")
        self.btn_mic.setCursor(Qt.CursorShape.PointingHandCursor)
        inp.addWidget(self.btn_mic)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask about the results, a label, a score, or Grad-CAM…  (English / العربية)")
        self.input.setMinimumHeight(46)
        inp.addWidget(self.input, 1)
        self.btn_send = button("Send", "send", "Primary")
        self.btn_send.setMinimumHeight(46)
        inp.addWidget(self.btn_send)
        chat.body.addLayout(inp)
        root.addWidget(chat, 1)
        self.body.addLayout(root, 1)

        # ---------------- wiring
        self.btn_send.clicked.connect(lambda: self.send(self.input.text()))
        self.input.returnPressed.connect(lambda: self.send(self.input.text()))
        self.btn_clear.clicked.connect(self.state.clear_chat)
        self.btn_stop.clicked.connect(self.stop_speaking)
        self.btn_mic.toggled.connect(self.toggle_mic)
        state.assistant_state_changed.connect(self._on_state)
        state.conversation_changed.connect(self._rebuild)
        state.session_changed.connect(lambda _s: self._refresh_context())
        state.settings_changed.connect(lambda _s: self._refresh_engine())
        state.gemini_status_changed.connect(lambda _r: self._refresh_engine())

        self._request_id = 0          # increases on every question; stale answers are ignored
        self._request_started = 0.0
        self._reveal = QTimer(self)
        self._reveal.timeout.connect(self._reveal_step)
        self._pending_question = ""
        self._waiting_speech: str | None = None     # speech id the tablet is still saying
        self._speech_guard = QTimer(self)
        self._speech_guard.setSingleShot(True)
        self._speech_guard.timeout.connect(self._speech_timeout)
        self._error_reset = QTimer(self)
        self._error_reset.setSingleShot(True)
        self._error_reset.timeout.connect(lambda: self.state.set_assistant_state(AssistantState.IDLE))
        self._reveal_bubble: Bubble | None = None
        self._reveal_pos = 0
        self._on_state(state.assistant_state)
        self._refresh_engine()
        self._refresh_context()
        self._rebuild()

    # ------------------------------------------------------------ actions --
    def send(self, text: str) -> bool:
        text = text.strip()
        if not text:
            return False
        if self.state.assistant_state in (AssistantState.PROCESSING, AssistantState.SPEAKING):
            self.state.notify.emit("warning", "Please wait for the current answer to finish (or press Stop).")
            return False
        if self.btn_mic.isChecked():           # typed question while recording: drop the recording
            self.btn_mic.blockSignals(True)
            self.btn_mic.setChecked(False)
            self.btn_mic.blockSignals(False)
            if hasattr(self, "_recorder") and self._recorder.recording:
                self._recorder.stop()
                self._mic_limit.stop()
            if self.state.assistant_state is AssistantState.LISTENING:
                self.state.set_assistant_state(AssistantState.IDLE)
        self.input.clear()
        self.state.add_chat("user", text)
        self.state.set_assistant_state(AssistantState.PROCESSING)
        self._pending_question = text
        self._request_id += 1
        rid, session = self._request_id, self.state.session
        self._request_started = time.monotonic()
        ctx = session.to_assistant_context() if session else {}
        history = history_for_gemini(session.conversation[:-1]) if session else []
        run_in_background(self.state.assistant_engine.reply, self.state.settings, text, ctx, history,
                          on_done=lambda r: self._on_reply(rid, session, r),
                          on_error=lambda msg: self._on_reply_error(rid, msg))
        return True

    def _on_reply(self, rid: int, session, reply: AssistantReply) -> None:  # noqa: ANN001
        if rid != self._request_id or self.state.session is not session \
                or self.state.assistant_state is not AssistantState.PROCESSING:
            return  # cancelled (Stop) or the user moved to another session
        if reply.gemini.status is not GeminiStatus.NOT_CONFIGURED:
            self.state.set_gemini_result(reply.gemini)
            if not reply.gemini.ok:
                self.state.notify.emit("warning", f"Gemini unavailable — showing a demo reply. {reply.gemini.message}")
        wait = MIN_THINKING_MS - int((time.monotonic() - self._request_started) * 1000)
        if wait > 0:
            QTimer.singleShot(wait, lambda: rid == self._request_id and
                              self.state.assistant_state is AssistantState.PROCESSING and self._deliver(reply))
        else:
            self._deliver(reply)

    def _on_reply_error(self, rid: int, msg: str) -> None:
        if rid != self._request_id:
            return
        self.state.set_assistant_state(AssistantState.ERROR)
        self.state.notify.emit("error", f"Assistant error: {msg[:200]}")
        self._error_reset.start(2500)

    def _deliver(self, reply: AssistantReply) -> None:
        spoken = reply.spoken
        self._waiting_speech = None
        if self.link is not None and self.link.server.running:
            sid, audible = self.link.speak(spoken)   # tablet: voice + lips · PC avatar: lips
            if audible == "display":
                self._waiting_speech = sid
                self._speech_guard.start(int(1000 * (len(spoken) * 0.09 * 2.5 + 10)))
        self._reveal_pos = 0
        self._reveal_bubble = None
        self._want_reveal = True
        self.state.add_chat("assistant", reply.text, reply.source, reply.note)
        self.state.set_assistant_state(AssistantState.SPEAKING)
        self._reveal.start(18)

    def _reveal_step(self) -> None:
        b = self._reveal_bubble
        if b is None:
            self._reveal.stop()
            return
        self._reveal_pos += 3
        b.text.setText(b.full_text[: self._reveal_pos])
        if self._reveal_pos >= len(b.full_text):
            self._finish_speaking()
        self._scroll_bottom()

    def _finish_speaking(self, force: bool = False) -> None:
        self._reveal.stop()
        if self._reveal_bubble is not None:
            self._reveal_bubble.text.setText(self._reveal_bubble.full_text)
        self._reveal_bubble = None
        if self._waiting_speech and not force:
            return   # the tablet is still talking: Speaking ends with its 'end' event
        self._waiting_speech = None
        self._speech_guard.stop()
        if self.state.assistant_state is AssistantState.SPEAKING:
            self.state.set_assistant_state(AssistantState.IDLE)

    def _on_speech_event(self, sid: str, event: str, detail: str) -> None:
        if sid != self._waiting_speech:
            return
        if event == "warning":
            msg = {"no-arabic-voice": "No Arabic voice on the tablet — lips move without sound. Install an Arabic "
                                      "TTS voice on the tablet."}.get(detail, f"Tablet voice: {detail}")
            self.state.notify.emit("warning", msg)
        elif event == "end":
            self._waiting_speech = None
            self._finish_speaking(force=True)
        elif event == "error":
            self._waiting_speech = None
            self._speech_guard.stop()
            self._finish_speaking(force=True)
            self.state.set_assistant_state(AssistantState.ERROR)
            self.state.notify.emit("error", f"Tablet speech failed: {detail or 'unknown error'}")
            self._error_reset.start(2500)

    def _speech_timeout(self) -> None:
        if self._waiting_speech:
            self._waiting_speech = None
            self._finish_speaking(force=True)

    def _load_avatar(self) -> None:
        if self.avatar_view is not None and self.link is not None and self.link.server.running:
            url = (f"http://127.0.0.1:{self.link.http_port}/display?t={self.link.token}"
                   f"&preview=1&view=avatar")
            if self.avatar_view.url().toString() != url:
                self.avatar_view.setUrl(QUrl(url))

    def stop_speaking(self) -> None:
        if self.link is not None and self.link.server.running:
            self.link.stop_speech()
        if self.state.assistant_state is AssistantState.SPEAKING:
            self._finish_speaking(force=True)
            self.state.notify.emit("info", "Stopped speaking.")
        elif self.state.assistant_state is AssistantState.PROCESSING:
            self._request_id += 1  # the answer still on its way will be ignored
            self.state.set_assistant_state(AssistantState.IDLE)
            self.state.notify.emit("info", "Request cancelled.")

    def toggle_mic(self, on: bool) -> None:
        """Push to talk: first press starts recording, second press transcribes and sends."""
        if not hasattr(self, "_recorder"):
            self._recorder = speech_input.MicRecorder()
            self._mic_limit = QTimer(self)
            self._mic_limit.setSingleShot(True)
            self._mic_limit.timeout.connect(lambda: self.btn_mic.isChecked() and self.btn_mic.setChecked(False))
        if on:
            if self.state.assistant_state in (AssistantState.PROCESSING, AssistantState.SPEAKING):
                self.stop_speaking()
            try:
                self._recorder.start()
            except speech_input.SpeechError as exc:
                self.btn_mic.blockSignals(True)
                self.btn_mic.setChecked(False)
                self.btn_mic.blockSignals(False)
                self.state.notify.emit("error", str(exc))
                return
            self._mic_limit.start(speech_input.MAX_SECONDS * 1000)
            self.state.set_assistant_state(AssistantState.LISTENING)
            return
        self._mic_limit.stop()
        if not self._recorder.recording:
            if self.state.assistant_state is AssistantState.LISTENING:
                self.state.set_assistant_state(AssistantState.IDLE)
            return
        audio = self._recorder.stop()
        self.btn_mic.setEnabled(False)
        self.state_desc.setText("Recognising your voice… (the first time loads the speech model)")
        s = self.state.settings
        run_in_background(speech_input.transcribe, audio, getattr(s, "stt_model_size", "small"),
                          getattr(s, "stt_language", "auto"),
                          on_done=self._on_transcript,
                          on_error=self._on_transcript_error)

    def _on_transcript(self, text: str) -> None:
        self.btn_mic.setEnabled(True)
        if self.state.assistant_state is AssistantState.LISTENING:
            self.state.set_assistant_state(AssistantState.IDLE)
        self.send(text)

    def _on_transcript_error(self, msg: str) -> None:
        self.btn_mic.setEnabled(True)
        if self.state.assistant_state is AssistantState.LISTENING:
            self.state.set_assistant_state(AssistantState.IDLE)
        self.state.notify.emit("warning", msg.split(": ", 1)[-1][:200])

    def preview_state(self, st: AssistantState) -> None:
        """Preview an animation without changing the real assistant state."""
        self.orb.set_state(st.value)
        if self.avatar_view is not None:
            self.avatar_view.page().runJavaScript(f"window.__smarteyePreviewState && window.__smarteyePreviewState('{st.value}')")
        title, desc = STATE_TEXT[st]
        self.state_title.setText(title)
        self.state_desc.setText(desc + "  (preview)")
        for s, b in self.state_chips.items():
            b.setChecked(s is st)

    # -------------------------------------------------------------- slots --
    def _on_state(self, st: AssistantState) -> None:
        self.orb.set_state(st.value)
        title, desc = STATE_TEXT[st]
        self.state_title.setText(title)
        self.state_desc.setText(desc)
        for s, b in self.state_chips.items():
            b.setChecked(s is st)
        busy = st in (AssistantState.PROCESSING, AssistantState.SPEAKING)
        self.btn_send.setEnabled(not busy)
        self.btn_stop.setEnabled(busy)
        for b in self.suggest_buttons:
            b.setEnabled(not busy)

    def _refresh_engine(self) -> None:
        s = self.state.settings
        self.engine_label.setText(f"Model: {s.gemini_model} · voice: tablet speaker in the box")
        self.engine_pill.set(*gemini_badge(s, self.state.gemini_last))

    def _refresh_context(self) -> None:
        s = self.state.session
        if s is None:
            self.ctx.set_items([("Session", "none"), ("Results", "no analysis yet")])
            return
        ctx = s.to_assistant_context()
        preds = ctx.get("model_predictions")
        q = ctx.get("image_quality")
        self.ctx.set_items([
            ("Session", ctx["session_id"]),
            ("Quality", q["status"] if isinstance(q, dict) else str(q)),
            ("Predictions", f"{len(preds)} label scores" if isinstance(preds, list) else "none yet"),
            ("Grad-CAM", "available" if ctx["gradcam"]["available"] else "not available"),
            ("Data type", "MOCK demo data" if ctx["results_are_mock_demo_data"] else
             ("model output" if isinstance(preds, list) else "—")),
        ])

    def _rebuild(self) -> None:
        while self.msgs.count() > 1:
            it = self.msgs.takeAt(1)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        conv = self.state.session.conversation if self.state.session else []
        if not conv:
            hello = Bubble("assistant", "Hello! I can explain this session’s quality check, model scores, labels and "
                                        "Grad-CAM. I don’t give diagnoses or treatment advice.",
                           datetime.now().strftime("%H:%M"))
            self._add_bubble(hello, "assistant")
        last: Bubble | None = None
        for t in conv:
            try:
                ts = datetime.fromisoformat(t.timestamp).astimezone().strftime("%H:%M")
            except ValueError:
                ts = ""
            last = Bubble(t.role, t.text, ts, getattr(t, "source", ""), getattr(t, "note", ""))
            self._add_bubble(last, t.role)
        if getattr(self, "_want_reveal", False) and last is not None and conv and conv[-1].role == "assistant":
            self._want_reveal = False
            self._reveal_bubble = last
            last.text.setText("")
        self._refresh_context()
        QTimer.singleShot(30, self._scroll_bottom)

    def _add_bubble(self, b: Bubble, role: str) -> None:
        row = QHBoxLayout()
        if role == "user":
            row.addStretch()
            row.addWidget(b)
        else:
            row.addWidget(b)
            row.addStretch()
        w = QWidget()
        w.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        self.msgs.addWidget(w)

    def _scroll_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def bubble_texts(self) -> list[str]:
        """Test helper: full text of every visible bubble."""
        out = []
        for i in range(1, self.msgs.count()):
            w = self.msgs.itemAt(i).widget()
            if w:
                b = w.findChild(Bubble)
                if b:
                    out.append(b.full_text)
        return out
