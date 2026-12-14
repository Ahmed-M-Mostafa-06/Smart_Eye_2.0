"""Push-to-talk speech input: record from the default microphone, transcribe locally with faster-whisper.

Runs offline after the first use (the Whisper model is downloaded once, about 460 MB for "small").
Recording happens on a sounddevice callback thread; transcription is meant to run in a worker thread.
"""

from __future__ import annotations

import logging
import threading

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000        # what Whisper expects
MAX_SECONDS = 30            # recording stops by itself after this
MIN_SECONDS = 0.4           # shorter clips are treated as "nothing said"

_model = None
_model_key: tuple[str, str] | None = None
_model_lock = threading.Lock()


class SpeechError(RuntimeError):
    """A clear, user-facing problem (no microphone, nothing heard, library missing)."""


class MicRecorder:
    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self._stream = None

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        try:
            import sounddevice as sd
        except Exception as exc:  # library or PortAudio missing
            raise SpeechError(f"sounddevice is not available ({exc}). Run SETUP.bat again.") from exc
        self._chunks = []
        try:
            sd.query_devices(kind="input")
        except Exception as exc:
            raise SpeechError("No microphone found. Plug one in or allow microphone access in "
                              "Windows Settings › Privacy & security › Microphone.") from exc

        def _cb(indata, _frames, _time, status) -> None:  # noqa: ANN001
            if status:
                log.debug("mic status: %s", status)
            self._chunks.append(indata[:, 0].copy())

        try:
            self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=_cb)
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise SpeechError(f"Could not open the microphone: {exc}") from exc

    def stop(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # pragma: no cover - device already gone
                pass
        audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
        self._chunks = []
        return audio[: SAMPLE_RATE * MAX_SECONDS]


def _get_model(size: str):  # noqa: ANN202
    global _model, _model_key
    key = (size, "cpu")
    with _model_lock:
        if _model is None or _model_key != key:
            try:
                from faster_whisper import WhisperModel
            except Exception as exc:
                raise SpeechError(f"faster-whisper is not available ({exc}). Run SETUP.bat again.") from exc
            log.info("Loading Whisper model '%s' (first time downloads it)", size)
            _model = WhisperModel(size, device="cpu", compute_type="int8")
            _model_key = key
        return _model


def transcribe(audio: np.ndarray, model_size: str = "small", language: str = "auto") -> str:
    """Return the spoken text. Raises SpeechError when nothing usable was heard."""
    if audio.size < SAMPLE_RATE * MIN_SECONDS:
        raise SpeechError("The recording was too short. Hold the microphone on while you speak.")
    if float(np.abs(audio).max()) < 0.01:
        raise SpeechError("No sound reached the microphone. Check the input device and its volume.")
    model = _get_model(model_size or "small")
    lang = None if (language or "auto").lower() == "auto" else language
    segments, _info = model.transcribe(audio, language=lang, vad_filter=True, beam_size=5)
    text = " ".join(s.text.strip() for s in segments).strip()
    if not text:
        raise SpeechError("No speech was recognised. Try again a little closer to the microphone.")
    return text
