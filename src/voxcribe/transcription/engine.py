"""Speech recognition engine built on Faster-Whisper."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from voxcribe.audio.processing import is_silent, prepare_audio
from voxcribe.config.settings import TranscriptionSettings

logger = logging.getLogger(__name__)


class TranscriptionError(RuntimeError):
    """Base error for recognition problems."""


class ModelLoadError(TranscriptionError):
    """The Whisper model cannot be loaded."""


class InferenceError(TranscriptionError):
    """The model failed while transcribing audio."""


@dataclass(frozen=True)
class TranscriptionSegment:
    """One recognized speech segment."""

    text: str
    start: float
    end: float


@dataclass(frozen=True)
class TranscriptionResult:
    """Recognized text plus language metadata for one audio chunk."""

    text: str
    language: str
    language_probability: float = 0.0
    segments: tuple[TranscriptionSegment, ...] = field(default_factory=tuple)
    duration_seconds: float = 0.0
    elapsed_seconds: float = 0.0

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()


class TranscriptionEngine(Protocol):
    """Interface used by the application layer. Tests implement this with fakes."""

    def load(self) -> None: ...

    def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult: ...


class FasterWhisperEngine:
    """Wrap ``faster_whisper.WhisperModel`` with lazy, thread-safe loading.

    Model loading is explicit and never happens in an audio callback. The model
    is loaded once and reused; calls to :meth:`transcribe` are serialized because
    a single Whisper model instance is not safe for concurrent use.
    """

    def __init__(
        self,
        settings: TranscriptionSettings,
        model_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._settings = settings
        self._model_factory = model_factory or self._build_model
        self._model: Any | None = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()

    @property
    def model_size(self) -> str:
        return self._settings.model_size

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """Load the model. Raises :class:`ModelLoadError` on failure."""
        with self._load_lock:
            if self._model is not None:
                return
            started = time.perf_counter()
            logger.info(
                "loading Whisper model (model=%s, device=%s, compute_type=%s)",
                self._settings.model_size,
                self._settings.device,
                self._settings.compute_type,
            )
            try:
                self._model = self._model_factory()
            except Exception as exc:
                raise ModelLoadError(
                    f"cannot load Whisper model {self._settings.model_size!r}: {exc}"
                ) from exc
            logger.info("Whisper model loaded in %.1fs", time.perf_counter() - started)

    def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe one chunk of mono ``float32`` audio.

        ``prompt`` is optional earlier text. Faster-Whisper uses it as
        ``initial_prompt`` so that the decoder continues the same sentence and
        keeps vocabulary across chunk boundaries. It is context, not
        translation, and it can bias the output; see the README limitations.
        """
        if sample_rate <= 0:
            raise InferenceError("sample_rate must be positive")
        audio = prepare_audio(audio)
        if audio.size == 0:
            raise InferenceError("cannot transcribe empty audio")

        requested_language = language if language is not None else self._settings.language
        if is_silent(audio, self._settings.silence_rms_threshold):
            logger.debug("skipping silent chunk of %s samples", audio.size)
            return TranscriptionResult(
                text="",
                language=requested_language or "unknown",
                duration_seconds=audio.size / sample_rate,
            )

        self.load()
        started = time.perf_counter()
        try:
            with self._infer_lock:
                segments_iter, info = self._model.transcribe(
                    audio,
                    language=requested_language,
                    beam_size=self._settings.beam_size,
                    vad_filter=True,
                    initial_prompt=(prompt or None),
                )
                segments = tuple(
                    TranscriptionSegment(
                        text=str(segment.text).strip(),
                        start=float(segment.start),
                        end=float(segment.end),
                    )
                    for segment in segments_iter
                )
        except Exception as exc:
            raise InferenceError(f"transcription failed: {exc}") from exc

        elapsed = time.perf_counter() - started
        text = " ".join(segment.text for segment in segments if segment.text).strip()
        detected_language = str(getattr(info, "language", requested_language or "unknown"))
        probability = float(getattr(info, "language_probability", 0.0) or 0.0)
        duration = float(getattr(info, "duration", audio.size / sample_rate))
        logger.info(
            "transcribed %.1fs of audio in %.2fs (language=%s, p=%.2f, chars=%s)",
            duration,
            elapsed,
            detected_language,
            probability,
            len(text),
        )
        return TranscriptionResult(
            text=text,
            language=detected_language,
            language_probability=probability,
            segments=segments,
            duration_seconds=duration,
            elapsed_seconds=elapsed,
        )

    def _build_model(self) -> Any:
        from faster_whisper import WhisperModel

        return WhisperModel(
            self._settings.model_size,
            device=self._settings.device,
            compute_type=self._settings.compute_type,
            download_root=self._settings.download_root,
        )
