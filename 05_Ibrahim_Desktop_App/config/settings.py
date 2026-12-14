"""Central application settings.

All values come from environment variables (optionally loaded from a local
``.env`` file). Secrets such as the Gemini API key are never hard-coded and are
never written back to disk by the application.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from config.paths import PROJECT_ROOT, app_paths  # noqa: F401  (PROJECT_ROOT re-exported)

MEDICAL_DISCLAIMER = (
    "SMART EYE 2.0 is an educational AI screening prototype, not a medical "
    "diagnostic tool. Results are experimental and must be reviewed by a "
    "qualified eye-care professional."
)


THINKING_LEVELS = ("low", "medium", "high")


class InferenceMode(str, Enum):
    """Where predictions come from."""

    LOCAL = "local"      # load Ahmed's model file inside the app
    BACKEND = "backend"  # call Mariam's inference API
    MOCK = "mock"        # clearly-labelled demo data, never shown as real


def _load_dotenv() -> None:
    """Load ``.env`` if python-dotenv is installed; silently skip otherwise."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    # Optional second place for secrets, outside the project folder (never inside Git).
    load_dotenv(app_paths().root / ".env", override=False)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        logging.getLogger(__name__).warning("Invalid int for %s=%r, using %d", name, raw, default)
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable snapshot of the configuration."""

    gemini_api_key: str = field(repr=False, default="")
    gemini_model: str = "gemini-3.8-flash"
    gemini_timeout_s: int = 45  # measured on Windows 2026-12-06: 30 s -> 504, 7.6 s answer with a longer deadline
    gemini_max_retries: int = 3
    gemini_thinking_level: str = "medium"  # Gemini 3 family: low | medium | high

    inference_mode: InferenceMode = InferenceMode.MOCK
    model_path: Path | None = None
    model_contract_path: Path = PROJECT_ROOT / "config" / "model_contract.json"
    backend_base_url: str = ""

    stt_model_size: str = "small"
    stt_language: str = "auto"
    tts_language: str = "en"

    log_level: str = "INFO"
    sessions_dir: Path = field(default_factory=lambda: app_paths().sessions)
    reports_dir: Path = field(default_factory=lambda: app_paths().reports)
    reduce_motion: bool = False

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    def load_model_contract(self) -> dict[str, Any]:
        """Read the shared Model Contract JSON."""
        with open(self.model_contract_path, encoding="utf-8") as fh:
            return json.load(fh)


def _resolve(path_str: str, default: Path | None) -> Path | None:
    if not path_str.strip():
        return default
    p = Path(path_str.strip())
    return p if p.is_absolute() else PROJECT_ROOT / p


def load_settings() -> Settings:
    """Build :class:`Settings` from the environment."""
    _load_dotenv()
    mode_raw = os.getenv("INFERENCE_MODE", "mock").strip().lower()
    try:
        mode = InferenceMode(mode_raw)
    except ValueError:
        logging.getLogger(__name__).warning("Unknown INFERENCE_MODE=%r, falling back to mock", mode_raw)
        mode = InferenceMode.MOCK

    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash",
        gemini_timeout_s=_env_int("GEMINI_TIMEOUT_SECONDS", 45),
        gemini_max_retries=_env_int("GEMINI_MAX_RETRIES", 3),
        gemini_thinking_level=(os.getenv("GEMINI_THINKING_LEVEL", "medium").strip().lower()
                               if os.getenv("GEMINI_THINKING_LEVEL", "").strip().lower() in THINKING_LEVELS
                               else "medium"),
        inference_mode=mode,
        model_path=_resolve(os.getenv("MODEL_PATH", ""), None),
        model_contract_path=_resolve(
            os.getenv("MODEL_CONTRACT_PATH", ""), PROJECT_ROOT / "config" / "model_contract.json"
        ),
        backend_base_url=os.getenv("BACKEND_BASE_URL", "").strip(),
        stt_model_size=os.getenv("STT_MODEL_SIZE", "small").strip() or "small",
        stt_language=os.getenv("STT_LANGUAGE", "auto").strip() or "auto",
        tts_language=os.getenv("TTS_LANGUAGE", "en").strip() or "en",
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        # Writable folders: relative values go to the per-user data folder, not the project.
        sessions_dir=app_paths().resolve(os.getenv("SESSIONS_DIR", ""), app_paths().sessions),
        reports_dir=app_paths().resolve(os.getenv("REPORTS_DIR", ""), app_paths().reports),
    )
