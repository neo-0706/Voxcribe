"""Background worker that turns queued audio chunks into transcript updates.

The worker owns the recognition thread. The audio callback only pushes samples
into the chunker, so capture never waits for inference. Chunks are processed one
at a time; a failed chunk is reported and the worker moves on to the next one.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import numpy as np

from voxcribe.audio.buffer import AudioChunker
from voxcribe.audio.processing import is_silent
from voxcribe.config.settings import Settings
from voxcribe.core.events import (
    EventBus,
    RecognitionError,
    RecognitionStarted,
    SessionError,
    TranscriptUpdate,
)
from voxcribe.core.transcript import TranscriptManager
from voxcribe.transcription.engine import TranscriptionEngine
from voxcribe.transcription.language import LanguageTracker

logger = logging.getLogger(__name__)

FatalCallback = Callable[[BaseException], None]


class RecognitionWorker:
    """Consume chunks from an :class:`AudioChunker` on a background thread."""

    def __init__(
        self,
        *,
        session_id: int,
        chunker: AudioChunker,
        engine: TranscriptionEngine,
        bus: EventBus,
        settings: Settings,
        transcript: TranscriptManager,
        language_tracker: LanguageTracker,
        sample_rate: int,
        on_fatal: FatalCallback | None = None,
        poll_seconds: float = 0.1,
    ) -> None:
        self._session_id = session_id
        self._chunker = chunker
        self._engine = engine
        self._bus = bus
        self._settings = settings
        self._transcript = transcript
        self._tracker = language_tracker
        self._sample_rate = sample_rate
        self._on_fatal = on_fatal
        self._poll_seconds = poll_seconds
        self._thread: threading.Thread | None = None
        self._dequeued = 0
        self._failed = 0
        self._silent = 0
        self._fatal_error: BaseException | None = None
        self._abort = threading.Event()

    @property
    def name(self) -> str:
        return f"voxcribe-worker-{self._session_id}"

    @property
    def chunks_processed(self) -> int:
        """Number of chunks dequeued from the audio queue."""
        return self._dequeued

    @property
    def chunks_failed(self) -> int:
        return self._failed

    @property
    def chunks_silent(self) -> int:
        """Chunks skipped because they hold no speech."""
        return self._silent

    @property
    def fatal_error(self) -> BaseException | None:
        return self._fatal_error

    def is_alive(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("worker already started")
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
        self._thread.start()

    def request_abort(self) -> None:
        """Ask the worker to stop after the chunk it is processing.

        Used when a session stop times out so that queued chunks are abandoned
        instead of holding the worker for a long time.
        """
        self._abort.set()

    def join(self, timeout: float | None = None) -> bool:
        """Wait for the thread. Returns True when the worker has stopped."""
        thread = self._thread
        if thread is None:
            return True
        if thread is threading.current_thread():
            return False
        thread.join(timeout)
        return not thread.is_alive()

    def _run(self) -> None:
        try:
            self._engine.load()
        except BaseException as exc:
            self._fatal_error = exc
            logger.error("model loading failed: %s", exc)
            self._bus.emit(SessionError(self._session_id, type(exc).__name__, str(exc)))
            if self._on_fatal is not None:
                try:
                    self._on_fatal(exc)
                except Exception:
                    logger.exception("fatal error handler failed")
            return

        while not self._abort.is_set():
            chunk = self._chunker.get(timeout=self._poll_seconds)
            if chunk is None:
                if self._chunker.is_closed:
                    break
                continue
            self._process(chunk)

        logger.debug(
            "recognition worker stopped (processed=%s, failed=%s)",
            self._dequeued,
            self._failed,
        )

    def _process(self, chunk: np.ndarray) -> None:
        silence_threshold = self._settings.transcription.silence_rms_threshold
        if is_silent(chunk, silence_threshold):
            self._silent += 1
            logger.debug("silent chunk skipped without inference (total=%s)", self._silent)
            return

        sequence = self._dequeued
        self._dequeued += 1
        audio_seconds = chunk.size / self._sample_rate
        self._bus.emit(RecognitionStarted(self._session_id, sequence, audio_seconds))

        try:
            result = self._engine.transcribe(
                chunk,
                self._sample_rate,
                language=self._settings.transcription.language,
                prompt=self._context_prompt(),
            )
        except Exception as exc:
            self._failed += 1
            logger.error("recognition failed for chunk %s: %s", sequence, exc)
            self._bus.emit(
                RecognitionError(self._session_id, sequence, type(exc).__name__, str(exc))
            )
            return

        if result.is_empty:
            logger.debug("chunk %s produced no text", sequence)
            return

        detected = result.language or "unknown"
        language = self._tracker.observe(
            detected, result.language_probability, audio_seconds, text=result.text
        )
        added = self._transcript.append(result.text, sequence=sequence, language=language)
        if not added:
            logger.debug("chunk %s only repeated the previous words; skipped", sequence)
            return

        queue_depth = self._chunker.pending_chunks
        self._bus.emit(
            TranscriptUpdate(
                session_id=self._session_id,
                sequence=sequence,
                text=added,
                transcript=self._transcript.text,
                language=language,
                language_probability=result.language_probability,
                detected_language=detected,
                audio_seconds=audio_seconds,
                elapsed_seconds=result.elapsed_seconds,
                dropped_chunks=self._chunker.dropped_chunks,
                language_certain=self._tracker.is_certain,
                queue_depth=queue_depth,
                backlog_seconds=queue_depth * self._settings.audio.chunk_seconds,
            )
        )

    def _context_prompt(self) -> str | None:
        """Tail of the committed transcript, used as context for the next chunk."""
        config = self._settings.transcription
        if not config.context_prompt or config.context_prompt_chars <= 0:
            return None
        text = self._transcript.text[-config.context_prompt_chars :].strip()
        return text or None
