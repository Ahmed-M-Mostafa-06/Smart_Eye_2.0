"""Data contracts shared by every part of Ibrahim's application.

These dataclasses are the *Session Result Schema* listed in the team plan as a
handoff from Mariam to Ibrahim. The assistant, the PDF report and the hologram
read ONLY these objects, so they never depend on how inference was performed
(local model, Mariam's backend, or mock data).

Rules enforced here:
* Model scores are stored exactly as produced — never rounded or re-scaled.
* Scores must match the label order of the Model Contract one-to-one.
* Mock data is always flagged with ``is_mock=True`` so the UI/PDF can label it.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class QualityStatus(str, Enum):
    ACCEPTED = "accepted"
    WARNING = "warning"
    REJECTED = "rejected"
    UNAVAILABLE = "unavailable"  # Rahma's module not connected yet


class ResultSource(str, Enum):
    LOCAL_MODEL = "local_model"
    BACKEND = "backend"
    MOCK = "mock"


class SchemaError(ValueError):
    """Raised when incoming data does not respect the contract."""


@dataclass(frozen=True)
class QualityResult:
    """Output of Rahma's Image Quality module."""

    status: QualityStatus
    reason: str = ""
    score: float | None = None

    def __post_init__(self) -> None:
        if self.score is not None and not (0.0 <= self.score <= 1.0):
            raise SchemaError(f"quality score must be in [0, 1], got {self.score}")


@dataclass(frozen=True)
class LabelPrediction:
    code: str                 # e.g. "D"
    name: str                 # e.g. "Diabetic Retinopathy"
    score: float              # raw sigmoid output, unchanged
    threshold: float | None   # per-label threshold from Ahmed, if provided
    predicted: bool           # score >= threshold (only when threshold known)


@dataclass(frozen=True)
class PredictionResult:
    """Output of the custom MobileNetV2 model."""

    labels: tuple[LabelPrediction, ...]
    model_version: str | None
    source: ResultSource

    @property
    def is_mock(self) -> bool:
        return self.source is ResultSource.MOCK

    @property
    def positive_labels(self) -> tuple[LabelPrediction, ...]:
        return tuple(lp for lp in self.labels if lp.predicted)

    @classmethod
    def from_scores(
        cls,
        scores: list[float],
        contract: dict[str, Any],
        source: ResultSource,
        model_version: str | None = None,
    ) -> "PredictionResult":
        """Build a result from raw sigmoid scores using the Model Contract.

        Raises:
            SchemaError: if the number of scores does not match the label order
                or a score is not a finite number in [0, 1].
        """
        out = contract["output"]
        order: list[str] = out["label_order"]
        names: dict[str, str] = out.get("label_names", {})
        thresholds: dict[str, float] | None = out.get("thresholds")

        if len(scores) != len(order):
            raise SchemaError(
                f"model returned {len(scores)} scores but contract defines {len(order)} labels"
            )

        labels: list[LabelPrediction] = []
        for code, s in zip(order, scores):
            s = float(s)
            if not math.isfinite(s) or not (0.0 <= s <= 1.0):
                raise SchemaError(f"score for {code} is not a sigmoid output: {s}")
            thr = None if thresholds is None else thresholds.get(code)
            labels.append(
                LabelPrediction(
                    code=code,
                    name=names.get(code, code),
                    score=s,
                    threshold=thr,
                    predicted=(thr is not None and s >= thr),
                )
            )
        return cls(labels=tuple(labels), model_version=model_version, source=source)


@dataclass(frozen=True)
class GradCamResult:
    """Output of Rahma's Grad-CAM module (paths to saved images)."""

    target_label: str
    heatmap_path: str | None = None
    overlay_path: str | None = None
    target_layer: str | None = None


@dataclass
class ChatTurn:
    role: str  # "user" | "assistant"
    text: str
    source: str = ""  # assistant turns: "gemini" (real Gemini answer) | "demo" (labelled fallback)
    note: str = ""    # model name for Gemini, or why the demo fallback was used
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class AnalysisSession:
    """Everything known about ONE analysed image. Never shared across images."""

    session_id: str = field(default_factory=lambda: f"SE-{uuid.uuid4().hex[:10].upper()}")
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    image_path: str | None = None
    image_info: dict[str, Any] = field(default_factory=dict)
    quality: QualityResult | None = None
    prediction: PredictionResult | None = None
    gradcam: GradCamResult | None = None
    conversation: list[ChatTurn] = field(default_factory=list)

    @property
    def is_mock(self) -> bool:
        return self.prediction is not None and self.prediction.is_mock

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_assistant_context(self) -> dict[str, Any]:
        """Minimal, non-sensitive context sent to Gemini for THIS session only.

        Contains no image pixels, no file paths and no personal data.
        """
        ctx: dict[str, Any] = {
            "session_id": self.session_id,
            "analysis_timestamp_utc": self.created_at,
            "results_are_mock_demo_data": self.is_mock,
        }
        if self.quality is None:
            ctx["image_quality"] = "not assessed yet"
        else:
            ctx["image_quality"] = {
                "status": self.quality.status.value,
                "reason": self.quality.reason,
                "score": self.quality.score,
            }
        if self.prediction is None:
            ctx["model_predictions"] = "no analysis has been run yet"
        else:
            ctx["model_predictions"] = [
                {
                    "label": f"{lp.name} ({lp.code})",
                    "sigmoid_score": lp.score,
                    "threshold": lp.threshold,
                    "above_threshold": lp.predicted if lp.threshold is not None else "threshold not provided",
                }
                for lp in self.prediction.labels
            ]
            ctx["model_version"] = self.prediction.model_version
        if self.gradcam is not None:
            ctx["gradcam"] = {
                "available": self.gradcam.overlay_path is not None,
                "explained_label": self.gradcam.target_label,
            }
        else:
            ctx["gradcam"] = {"available": False}
        return ctx
