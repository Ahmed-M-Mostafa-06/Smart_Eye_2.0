"""Clearly-labelled demo implementations used until real components arrive.

Everything produced here carries ``ResultSource.MOCK`` and visible "MOCK" /
"SYNTHETIC" markings, so it can never be mistaken for real model output.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from config.settings import PROJECT_ROOT
from integration.analysis_service import AnalysisOutput
from integration.schemas import (
    GradCamResult,
    PredictionResult,
    QualityResult,
    QualityStatus,
    ResultSource,
)

DEMO_IMAGE_PATH = PROJECT_ROOT / "assets" / "images" / "demo_fundus_synthetic.png"
MOCK_MODEL_VERSION = "mock-demo (no trained model loaded)"


# ------------------------------------------------------------ demo image --
def generate_demo_fundus(path: Path = DEMO_IMAGE_PATH, size: int = 1024, seed: int = 7) -> Path:
    """Draw a SYNTHETIC fundus-like picture (not a real patient image)."""
    rng = np.random.default_rng(seed)
    h = w = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy, r = w / 2, h / 2, size * 0.46
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / r

    base = np.zeros((h, w, 3), np.float32)
    shade = np.clip(1.0 - 0.55 * d**2, 0, 1)
    base[..., 2] = 175 * shade + 25   # R
    base[..., 1] = 70 * shade + 12    # G
    base[..., 0] = 28 * shade + 6     # B

    # macula (darker) and optic disc (bright)
    mx, my = cx + size * 0.02, cy + size * 0.02
    mac = np.exp(-(((xx - mx) ** 2 + (yy - my) ** 2) / (2 * (size * 0.07) ** 2)))
    base *= (1 - 0.35 * mac)[..., None]
    dx, dy = cx - size * 0.22, cy - size * 0.03
    disc = np.exp(-(((xx - dx) ** 2 + (yy - dy) ** 2) / (2 * (size * 0.045) ** 2)))
    base[..., 2] += 80 * disc
    base[..., 1] += 150 * disc
    base[..., 0] += 90 * disc

    img = np.clip(base, 0, 255).astype(np.uint8)

    # vessels: random walks leaving the disc
    for k in range(10):
        ang = rng.uniform(0, 2 * np.pi)
        x, y = dx, dy
        thick = int(rng.integers(5, 9))
        for _ in range(140):
            ang += rng.normal(0, 0.12)
            nx, ny = x + 5 * np.cos(ang), y + 5 * np.sin(ang)
            if (nx - cx) ** 2 + (ny - cy) ** 2 > (r * 0.98) ** 2:
                break
            cv2.line(img, (int(x), int(y)), (int(nx), int(ny)), (18, 24, 105), max(1, thick), cv2.LINE_AA)
            x, y = nx, ny
            if rng.random() < 0.03:
                thick = max(1, thick - 1)

    img = cv2.GaussianBlur(img, (0, 0), 1.2)
    noise = rng.normal(0, 3, img.shape)
    img = np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    mask = (d <= 1.0).astype(np.uint8)
    img *= mask[..., None]
    cv2.putText(img, "SYNTHETIC DEMO IMAGE - NOT A PATIENT", (24, h - 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (120, 120, 120), 2, cv2.LINE_AA)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)
    return path


def ensure_demo_image() -> Path:
    """The demo image ships with the project; if it is missing, draw it into the user cache
    (the project folder may be read-only)."""
    if DEMO_IMAGE_PATH.exists():
        return DEMO_IMAGE_PATH
    from config.paths import app_paths

    cached = app_paths().cache / DEMO_IMAGE_PATH.name
    if not cached.exists():
        generate_demo_fundus(cached)
    return cached


# --------------------------------------------------------- mock analysis --
class MockAnalysisService:
    """Deterministic fake results (same image -> same numbers), flagged MOCK."""

    source = ResultSource.MOCK
    display_name = "Mock data (demo)"

    def __init__(self, contract: dict[str, Any], delay_s: float = 1.2) -> None:
        self.contract = contract
        self.delay_s = delay_s

    def analyze(self, image_path: str, session_id: str, work_dir: str) -> AnalysisOutput:
        data = Path(image_path).read_bytes()
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("The file could not be decoded as an image.")
        seed = int(hashlib.sha256(data).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        time.sleep(self.delay_s)  # lets the UI show the ANALYZING state

        quality = QualityResult(
            status=QualityStatus.ACCEPTED,
            reason="MOCK — Image Quality module (Rahma) not connected yet.",
            score=round(float(rng.uniform(0.72, 0.95)), 4),
        )
        n = len(self.contract["output"]["label_order"])
        scores = rng.beta(0.6, 3.0, n)
        scores[int(rng.integers(0, n))] = rng.uniform(0.55, 0.9)
        prediction = PredictionResult.from_scores(
            [float(s) for s in scores], self.contract, ResultSource.MOCK, MOCK_MODEL_VERSION
        )
        top = max(prediction.labels, key=lambda lp: lp.score)
        out_dir = Path(work_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        overlay, heat = self._mock_gradcam(img, rng)
        overlay_path = out_dir / f"{session_id}_gradcam_MOCK.png"
        heat_path = out_dir / f"{session_id}_heatmap_MOCK.png"
        cv2.imwrite(str(overlay_path), overlay)
        cv2.imwrite(str(heat_path), heat)
        gradcam = GradCamResult(
            target_label=top.code,
            heatmap_path=str(heat_path),
            overlay_path=str(overlay_path),
            target_layer="MOCK (Grad-CAM module from Rahma not connected)",
        )
        return AnalysisOutput(quality=quality, prediction=prediction, gradcam=gradcam)

    @staticmethod
    def _mock_gradcam(img: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
        h, w = img.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        cam = np.zeros((h, w), np.float32)
        for _ in range(3):
            px, py = rng.uniform(0.3, 0.7) * w, rng.uniform(0.3, 0.7) * h
            s = rng.uniform(0.06, 0.14) * w
            cam += rng.uniform(0.5, 1.0) * np.exp(-(((xx - px) ** 2 + (yy - py) ** 2) / (2 * s**2)))
        cam = (cam / cam.max() * 255).astype(np.uint8)
        heat = cv2.applyColorMap(cam, cv2.COLORMAP_JET)
        fundus = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) > 12)[..., None]  # keep heat inside the eye
        heat = np.where(fundus, heat, 0).astype(np.uint8)
        overlay = np.where(fundus, cv2.addWeighted(img, 0.6, heat, 0.4, 0), img).astype(np.uint8)
        for im in (overlay, heat):
            scale = max(0.6, w / 1300)
            cv2.putText(im, "MOCK GRAD-CAM", (int(w * 0.03), int(h * 0.07)),
                        cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)
        return overlay, heat


# -------------------------------------------------------- mock assistant --
DEMO_PREFIX = "[Demo reply — Gemini not connected] "


def mock_assistant_reply(question: str, context: dict[str, Any]) -> str:
    """Rule-based placeholder that only reads the current session context."""
    q = question.lower()
    preds = context.get("model_predictions")
    if isinstance(preds, list):
        top = max(preds, key=lambda p: p["sigmoid_score"])
        mock_note = " These are MOCK demo numbers, not real model output." if context.get(
            "results_are_mock_demo_data") else ""
        if any(k in q for k in ("score", "result", "نتيجة", "درجة")):
            return (DEMO_PREFIX + f"The highest score in session {context['session_id']} is "
                    f"{top['label']} = {top['sigmoid_score']:.4f}. A sigmoid score is a model output, "
                    f"not a medical probability or diagnosis.{mock_note}")
        if "grad" in q or "heatmap" in q:
            return (DEMO_PREFIX + "Grad-CAM highlights image regions that influenced the model's score. "
                    "It is a visual explanation aid, not proof of where a disease is." + mock_note)
    else:
        if any(k in q for k in ("score", "result", "نتيجة")):
            return DEMO_PREFIX + "No analysis has been run in this session yet. Upload an image and run the analysis first."
    if any(k in q for k in ("how", "use", "upload", "ازاي", "كيف")):
        return (DEMO_PREFIX + "Open Retina Viewer, upload a fundus image, then press Run Analysis. "
                "Results, Grad-CAM and the report will use that session only.")
    return (DEMO_PREFIX + "I can explain the current session's results, labels, scores and Grad-CAM. "
            "I cannot give a diagnosis or treatment advice.")
