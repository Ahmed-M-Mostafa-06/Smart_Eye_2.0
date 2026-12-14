"""BackendService: converts the team API's JSON into the app's schemas (no network needed)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from config.settings import PROJECT_ROOT
from integration.backend_service import BackendError, BackendService
from integration.schemas import QualityStatus, ResultSource

CONTRACT = json.loads((PROJECT_ROOT / "config" / "model_contract.json").read_text(encoding="utf-8"))
PNG = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")).decode()


def _ok(scores: dict[str, float], message: str | None = None) -> dict:
    preds = [{"label": k, "score": v} for k, v in scores.items()]
    top = max(scores, key=scores.get)
    return {"status": "ok", "quality": {"accepted": True, "score": 0.91, "reason": None},
            "predictions": preds, "top_label": top, "confidence": "low" if message else "normal",
            "message": message, "gradcam": {"class": top, "overlay_png_base64": PNG, "heatmap_png_base64": PNG}}


def test_contract_is_confirmed_and_matches_backend() -> None:
    assert CONTRACT["status"] == "CONFIRMED"
    assert CONTRACT["output"]["label_order"] == ["N", "D", "G", "C", "M"]


def test_confident_result_marks_only_the_top_class(tmp_path: Path) -> None:
    svc = BackendService(CONTRACT, "http://x")
    out = svc.to_output(_ok({"N": 0.05, "D": 0.85, "G": 0.04, "C": 0.03, "M": 0.03}), "SE-1", str(tmp_path))
    assert out.prediction.source is ResultSource.BACKEND and not out.prediction.is_mock
    assert [lp.code for lp in out.prediction.positive_labels] == ["D"]
    assert out.quality.status is QualityStatus.ACCEPTED
    assert Path(out.gradcam.overlay_path).exists() and out.gradcam.target_label == "D"


def test_uncertain_result_marks_nothing(tmp_path: Path) -> None:
    svc = BackendService(CONTRACT, "http://x")
    out = svc.to_output(_ok({"N": 0.40, "D": 0.35, "G": 0.10, "C": 0.10, "M": 0.05}, "not confident"), "SE-2", str(tmp_path))
    assert out.prediction.positive_labels == ()
    assert "not confident" in out.quality.reason


def test_rejected_image_has_no_prediction(tmp_path: Path) -> None:
    svc = BackendService(CONTRACT, "http://x")
    out = svc.to_output({"status": "rejected", "quality": {"accepted": False, "score": 0.2, "reason": "Image too dark"}},
                        "SE-3", str(tmp_path))
    assert out.quality.status is QualityStatus.REJECTED and out.quality.reason == "Image too dark"
    assert out.prediction is None and out.gradcam is None


def test_unreachable_backend_gives_clear_error(tmp_path: Path) -> None:
    img = tmp_path / "eye.png"
    img.write_bytes(base64.b64decode(PNG))
    svc = BackendService(CONTRACT, "http://127.0.0.1:9", timeout_s=2)
    with pytest.raises(BackendError, match="not reachable"):
        svc.analyze(str(img), "SE-4", str(tmp_path))


def test_empty_url_refused() -> None:
    with pytest.raises(BackendError):
        BackendService(CONTRACT, "")
