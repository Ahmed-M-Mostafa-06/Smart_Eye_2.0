"""Application state + event bus shared by every page.

Pages never talk to each other directly; they react to these signals. The
hologram, the header badges and the dashboard all stay in sync this way.
"""

from __future__ import annotations

import dataclasses
import logging
from enum import Enum
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PySide6.QtCore import QObject, Signal

from config.settings import InferenceMode, Settings
from core.workers import run_in_background
from integration.analysis_service import AnalysisOutput, AnalysisService
from integration.schemas import AnalysisSession, ChatTurn, QualityStatus

log = logging.getLogger(__name__)

SUPPORTED_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


class AppPhase(str, Enum):
    IDLE = "idle"
    IMAGE_LOADED = "image_loaded"
    ANALYZING = "analyzing"
    RESULTS_READY = "results_ready"
    ERROR = "error"


class AssistantState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    ERROR = "error"


class AppState(QObject):
    session_changed = Signal(object)          # AnalysisSession | None
    phase_changed = Signal(object)            # AppPhase
    assistant_state_changed = Signal(object)  # AssistantState
    conversation_changed = Signal()
    settings_changed = Signal(object)         # Settings
    gemini_status_changed = Signal(object)    # GeminiResult | None
    notify = Signal(str, str)                 # (level, message) -> toast

    def __init__(self, settings: Settings, contract: dict[str, Any], service: AnalysisService) -> None:
        super().__init__()
        self.settings = settings
        self.contract = contract
        self.service = service
        self.session: AnalysisSession | None = None
        self.history: list[AnalysisSession] = []
        self.phase = AppPhase.IDLE
        self.assistant_state = AssistantState.IDLE
        self.last_error: str | None = None
        self.gemini_last = None  # GeminiResult of the latest real request; None = not verified yet
        from ai.assistant_engine import AssistantEngine

        self.assistant_engine = AssistantEngine()

    # ---------------------------------------------------------- derived --
    @property
    def contract_confirmed(self) -> bool:
        return self.contract.get("status") == "CONFIRMED"

    @property
    def uses_mock(self) -> bool:
        return self.settings.inference_mode is InferenceMode.MOCK or self.service.source.value == "mock"

    # ----------------------------------------------------------- phases --
    def _set_phase(self, phase: AppPhase) -> None:
        self.phase = phase
        self.phase_changed.emit(phase)

    def set_assistant_state(self, state: AssistantState) -> None:
        if state is not self.assistant_state:
            self.assistant_state = state
            self.assistant_state_changed.emit(state)

    def update_settings(self, **changes: Any) -> None:
        old = self.settings
        self.settings = dataclasses.replace(self.settings, **changes)
        if (old.gemini_api_key, old.gemini_model) != (self.settings.gemini_api_key, self.settings.gemini_model):
            self.gemini_last = None  # a new model/key is not verified until a real request succeeds
            self.gemini_status_changed.emit(None)
        self.settings_changed.emit(self.settings)

    def set_gemini_result(self, result: Any) -> None:
        """Remember the outcome of the latest real Gemini request (test or chat)."""
        self.gemini_last = result
        self.gemini_status_changed.emit(result)

    # ---------------------------------------------------------- session --
    def load_image(self, path: str | Path) -> bool:
        """Start a NEW isolated session for ``path``. Returns False on failure."""
        p = Path(path)
        if p.suffix.lower() not in SUPPORTED_EXT:
            self.notify.emit("error", f"Unsupported file type: {p.suffix or 'none'}")
            return False
        if not p.exists():
            self.notify.emit("error", f"File not found: {p.name}")
            return False
        data = np.fromfile(str(p), dtype=np.uint8)  # handles non-ASCII Windows paths
        img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
        if img is None:
            self.notify.emit("error", f"'{p.name}' is damaged or not a readable image.")
            return False
        h, w = img.shape[:2]
        ch = 1 if img.ndim == 2 else img.shape[2]
        gray = img if ch == 1 else cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2GRAY)
        info = {
            "file_name": p.name,
            "format": p.suffix.lower().lstrip(".").upper(),
            "width": w,
            "height": h,
            "channels": ch,
            "bit_depth": int(img.dtype.itemsize * 8),
            "file_size_kb": round(p.stat().st_size / 1024, 1),
            "mean_brightness": round(float(gray.mean()), 1),
        }
        self.session = AnalysisSession(image_path=str(p), image_info=info)
        self.last_error = None
        self.session_changed.emit(self.session)
        self.conversation_changed.emit()
        self._set_phase(AppPhase.IMAGE_LOADED)
        self.notify.emit("info", f"New session {self.session.session_id} — {p.name}")
        return True

    def run_analysis(self) -> bool:
        if self.session is None or self.session.image_path is None:
            self.notify.emit("warning", "Load a retinal image first.")
            return False
        if self.phase is AppPhase.ANALYZING:
            return False
        session = self.session
        self._set_phase(AppPhase.ANALYZING)
        work_dir = str(self.settings.sessions_dir / session.session_id)
        run_in_background(
            self.service.analyze, session.image_path, session.session_id, work_dir,
            on_done=lambda out: self._on_analysis_done(session, out),
            on_error=lambda msg: self._on_analysis_error(session, msg),
        )
        return True

    def _on_analysis_done(self, session: AnalysisSession, out: AnalysisOutput) -> None:
        if session is not self.session:  # user moved on; never mix sessions
            log.info("Discarding stale result for %s", session.session_id)
            return
        session.quality = out.quality
        session.prediction = out.prediction if out.quality.status is not QualityStatus.REJECTED else None
        session.gradcam = out.gradcam if session.prediction is not None else None
        if session not in self.history:
            self.history.insert(0, session)
            del self.history[20:]
        self.session_changed.emit(session)
        self._set_phase(AppPhase.RESULTS_READY)
        tag = " (MOCK data)" if session.is_mock else ""
        self.notify.emit("success", f"Analysis complete{tag}.")

    def _on_analysis_error(self, session: AnalysisSession, msg: str) -> None:
        if session is not self.session:
            return
        self.last_error = msg
        self._set_phase(AppPhase.ERROR)
        self.notify.emit("error", f"Analysis failed: {msg}")

    def select_history(self, session_id: str) -> None:
        for s in self.history:
            if s.session_id == session_id:
                self.session = s
                self.session_changed.emit(s)
                self.conversation_changed.emit()
                self._set_phase(AppPhase.RESULTS_READY if s.prediction else AppPhase.IMAGE_LOADED)
                return

    # ------------------------------------------------------ conversation --
    def add_chat(self, role: str, text: str, source: str = "", note: str = "") -> None:
        if self.session is None:
            self.session = AnalysisSession()
            self.session_changed.emit(self.session)
        self.session.conversation.append(ChatTurn(role=role, text=text, source=source, note=note))
        self.conversation_changed.emit()

    def clear_chat(self) -> None:
        if self.session is not None:
            self.session.conversation.clear()
        self.conversation_changed.emit()
