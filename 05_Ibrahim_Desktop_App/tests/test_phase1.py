"""Phase 1 tests: contracts, settings, and the project inspector."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from config.settings import InferenceMode, PROJECT_ROOT, load_settings
from integration.schemas import (
    AnalysisSession,
    PredictionResult,
    QualityResult,
    QualityStatus,
    ResultSource,
    SchemaError,
)
from tools.inspect_project import detect_format, scan

CONTRACT = json.loads((PROJECT_ROOT / "config" / "model_contract.json").read_text(encoding="utf-8"))
N_LABELS = len(CONTRACT["output"]["label_order"])


# ---------------------------------------------------------------- schemas --
def test_scores_are_kept_exactly() -> None:
    scores = [0.123456789, 0.9, 0.0, 1.0, 0.5, 0.33, 0.01, 0.75][:N_LABELS]
    r = PredictionResult.from_scores(scores, CONTRACT, ResultSource.LOCAL_MODEL)
    assert [lp.score for lp in r.labels] == scores
    assert [lp.code for lp in r.labels] == CONTRACT["output"]["label_order"]


def test_wrong_number_of_scores_rejected() -> None:
    with pytest.raises(SchemaError):
        PredictionResult.from_scores([0.1, 0.2], CONTRACT, ResultSource.LOCAL_MODEL)


@pytest.mark.parametrize("bad", [1.5, -0.1, float("nan")])
def test_non_sigmoid_scores_rejected(bad: float) -> None:
    scores = [0.1] * N_LABELS
    scores[0] = bad
    with pytest.raises(SchemaError):
        PredictionResult.from_scores(scores, CONTRACT, ResultSource.LOCAL_MODEL)


def test_no_threshold_means_no_positive_claim() -> None:
    contract = json.loads(json.dumps(CONTRACT))
    contract["output"]["thresholds"] = None
    r = PredictionResult.from_scores([0.99] * N_LABELS, contract, ResultSource.LOCAL_MODEL)
    assert r.positive_labels == ()


def test_thresholds_applied_per_label() -> None:
    contract = json.loads(json.dumps(CONTRACT))
    order = contract["output"]["label_order"]
    contract["output"]["thresholds"] = {c: 0.5 for c in order}
    contract["output"]["thresholds"][order[1]] = 0.8
    scores = [0.6] * N_LABELS
    r = PredictionResult.from_scores(scores, contract, ResultSource.LOCAL_MODEL)
    flags = {lp.code: lp.predicted for lp in r.labels}
    assert flags[order[0]] is True and flags[order[1]] is False


def test_mock_flag_propagates_to_session_and_context() -> None:
    s = AnalysisSession()
    s.prediction = PredictionResult.from_scores([0.1] * N_LABELS, CONTRACT, ResultSource.MOCK)
    assert s.is_mock
    assert s.to_assistant_context()["results_are_mock_demo_data"] is True


def test_sessions_are_isolated() -> None:
    a, b = AnalysisSession(), AnalysisSession()
    a.quality = QualityResult(QualityStatus.REJECTED, "too dark", 0.1)
    assert a.session_id != b.session_id
    assert b.quality is None
    assert b.to_assistant_context()["image_quality"] == "not assessed yet"


def test_context_has_no_paths() -> None:
    s = AnalysisSession(image_path="C:/Users/someone/eye.jpg")
    assert "eye.jpg" not in json.dumps(s.to_assistant_context())


def test_quality_score_range() -> None:
    with pytest.raises(SchemaError):
        QualityResult(QualityStatus.ACCEPTED, "", 2.0)


# --------------------------------------------------------------- settings --
def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("GEMINI_API_KEY", "INFERENCE_MODE", "GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)
    s = load_settings()
    assert s.inference_mode is InferenceMode.MOCK
    assert not s.gemini_configured
    assert s.gemini_model == "gemini-3.8-flash"


def test_api_key_hidden_from_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET-123")
    s = load_settings()
    assert s.gemini_configured
    assert "SECRET-123" not in repr(s)


def test_bad_mode_falls_back_to_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("config.settings._load_dotenv", lambda: None)
    monkeypatch.setenv("INFERENCE_MODE", "magic")
    assert load_settings().inference_mode is InferenceMode.MOCK


# -------------------------------------------------------------- inspector --
def _make_fixture_tree(tmp: Path) -> None:
    (tmp / "a.h5").write_bytes(b"\x89HDF\r\n\x1a\n" + b"\0" * 32)
    with zipfile.ZipFile(tmp / "b.keras", "w") as z:
        z.writestr("config.json", "{}")
        z.writestr("metadata.json", "{}")
        z.writestr("model.weights.h5", "")
    with zipfile.ZipFile(tmp / "c.pth", "w") as z:
        z.writestr("archive/data.pkl", "")
    sm = tmp / "export" / "saved"
    sm.mkdir(parents=True)
    (sm / "saved_model.pb").write_bytes(b"\0")
    (tmp / "labels.json").write_text("[]")
    (tmp / "grad_cam.py").write_text("")
    (tmp / "quality_check.py").write_text("")


def test_detect_formats(tmp_path: Path) -> None:
    _make_fixture_tree(tmp_path)
    assert detect_format(tmp_path / "a.h5")[0].startswith("Keras HDF5")
    assert detect_format(tmp_path / "b.keras")[0].startswith("Keras 3")
    assert detect_format(tmp_path / "c.pth")[0].startswith("PyTorch")
    assert detect_format(tmp_path / "export" / "saved")[0] == "TensorFlow SavedModel"


def test_scan_finds_everything(tmp_path: Path) -> None:
    _make_fixture_tree(tmp_path)
    r = scan(tmp_path)
    assert len(r.models) == 4
    assert any("labels.json" in f for f in r.label_files)
    assert r.team_modules["gradcam"] and r.team_modules["quality"]


def test_scan_empty_warns(tmp_path: Path) -> None:
    r = scan(tmp_path)
    assert r.models == []
    assert any("MOCK" in w for w in r.warnings)
