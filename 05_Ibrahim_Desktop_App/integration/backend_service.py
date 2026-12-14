"""Real analysis through the team backend API (Mariam's FastAPI server).

Implements the same interface as :class:`MockAnalysisService`, so the pages,
the assistant, the PDF preview and the hologram do not change.

The backend does everything model-related: Rahma's quality check, the
preprocessing (retina crop, 384 px, CLAHE), Ahmed's 3-model ensemble with
test-time augmentation, and Rahma's Grad-CAM. This class only sends the image
file and converts the JSON answer into the app's schemas.

    POST {BACKEND_BASE_URL}/analyze   (multipart field "file")
"""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Any

import requests

from integration.analysis_service import AnalysisOutput
from integration.schemas import (
    GradCamResult,
    PredictionResult,
    QualityResult,
    QualityStatus,
    ResultSource,
    SchemaError,
)

log = logging.getLogger(__name__)

MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".bmp": "image/bmp",
        ".tif": "image/tiff", ".tiff": "image/tiff"}


class BackendError(RuntimeError):
    """The backend could not be reached or refused the request; the message is shown to the user."""


class BackendService:
    source = ResultSource.BACKEND
    display_name = "Team backend API (real model)"

    def __init__(self, contract: dict[str, Any], base_url: str, timeout_s: float = 120.0) -> None:
        if not base_url:
            raise BackendError("BACKEND_BASE_URL is empty. Set it in .env or in Settings.")
        self.contract = contract
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    # ------------------------------------------------------------- API --
    def health(self) -> dict[str, Any]:
        r = requests.get(f"{self.base_url}/health", timeout=10)
        r.raise_for_status()
        return r.json()

    def analyze(self, image_path: str, session_id: str, work_dir: str) -> AnalysisOutput:
        path = Path(image_path)
        data = path.read_bytes()
        mime = MIME.get(path.suffix.lower(), "application/octet-stream")
        try:
            r = requests.post(f"{self.base_url}/analyze", files={"file": (path.name, data, mime)},
                              timeout=self.timeout_s)
        except requests.exceptions.RequestException as exc:
            raise BackendError(f"The backend is not reachable at {self.base_url} ({type(exc).__name__}). "
                               "Start it with: uvicorn app:app --host 0.0.0.0 --port 8000") from exc
        if r.status_code != 200:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise BackendError(f"The backend refused the image (HTTP {r.status_code}): {detail}")
        return self.to_output(r.json(), session_id, work_dir)

    # ------------------------------------------------------- conversion --
    def to_output(self, res: dict[str, Any], session_id: str, work_dir: str) -> AnalysisOutput:
        q = res.get("quality") or {}
        score = q.get("score")
        score = None if score is None else min(1.0, max(0.0, float(score)))
        if res.get("status") == "rejected" or not q.get("accepted", False):
            quality = QualityResult(QualityStatus.REJECTED, q.get("reason") or "Image rejected by the quality check.", score)
            return AnalysisOutput(quality=quality, prediction=None, gradcam=None)

        reason = res.get("message") or ""          # set when the model is uncertain
        quality = QualityResult(QualityStatus.ACCEPTED, reason, score)

        by_code = {p["label"]: float(p["score"]) for p in res.get("predictions", [])}
        order = self.contract["output"]["label_order"]
        missing = [c for c in order if c not in by_code]
        if missing:
            raise SchemaError(f"backend did not return scores for {missing}; check that the contract matches the model")
        version = self.contract.get("model", {}).get("version")
        prediction = PredictionResult.from_scores([by_code[c] for c in order], self.contract, ResultSource.BACKEND,
                                                  model_version=version)

        gradcam = None
        g = res.get("gradcam")
        if isinstance(g, dict) and g.get("overlay_png_base64"):
            out_dir = Path(work_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            overlay_path = out_dir / f"{session_id}_gradcam.png"
            overlay_path.write_bytes(base64.b64decode(g["overlay_png_base64"]))
            heat_path = None
            if g.get("heatmap_png_base64"):
                heat_path = out_dir / f"{session_id}_heatmap.png"
                heat_path.write_bytes(base64.b64decode(g["heatmap_png_base64"]))
            gradcam = GradCamResult(target_label=g.get("class") or res.get("top_label", ""),
                                    heatmap_path=None if heat_path is None else str(heat_path),
                                    overlay_path=str(overlay_path), target_layer="top_activation")
        elif res.get("gradcam_error"):
            log.warning("Grad-CAM failed on the backend: %s", res["gradcam_error"])
        return AnalysisOutput(quality=quality, prediction=prediction, gradcam=gradcam)
