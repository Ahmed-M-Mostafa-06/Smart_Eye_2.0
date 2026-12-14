"""Maps application state to the hologram scene (shared by preview and Phase 6 3D)."""

from __future__ import annotations

from core.app_state import AppPhase, AssistantState


def scene_for(phase: AppPhase, assistant: AssistantState) -> str:
    """Scene rules from the architecture document.

    Assistant activity (listening / thinking / speaking / error) takes priority,
    then the analysis phase.
    """
    if assistant in (AssistantState.LISTENING, AssistantState.PROCESSING, AssistantState.SPEAKING,
                     AssistantState.ERROR):
        return "assistant"
    if phase is AppPhase.ANALYZING:
        return "analysis"
    if phase is AppPhase.RESULTS_READY:
        return "results"
    return "retina"
