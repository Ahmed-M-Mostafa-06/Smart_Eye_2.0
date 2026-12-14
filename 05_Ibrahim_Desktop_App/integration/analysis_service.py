"""The single seam between the GUI and whatever produces analysis results.

The GUI only knows :class:`AnalysisService`. Phase 3 adds ``LocalModelService``
(Ahmed's model file) and ``BackendService`` (Mariam's API) implementing the
same interface — the pages do not change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from integration.schemas import GradCamResult, PredictionResult, QualityResult, ResultSource


@dataclass(frozen=True)
class AnalysisOutput:
    quality: QualityResult
    prediction: PredictionResult | None  # None when quality is REJECTED
    gradcam: GradCamResult | None


class AnalysisService(Protocol):
    source: ResultSource
    display_name: str

    def analyze(self, image_path: str, session_id: str, work_dir: str) -> AnalysisOutput:
        """Blocking call; always executed on a background worker."""
        ...
