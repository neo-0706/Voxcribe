"""Development harness for the live pipeline.

``voxcribe mic`` uses this class. It prints committed text and detected language
in the terminal, and it stops a session cleanly. It is not the product UI.

``transcribe_samples`` keeps the Phase 1 file check: it chunks audio that is
already captured and runs it through the same engine and transcript rules.
"""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable

import numpy as np

from voxcribe.audio.buffer import AudioChunker
from voxcribe.config.settings import Settings
from voxcribe.core.events import (
    RecognitionError,
    SessionError,
    SessionState,
    SessionStateChanged,
    TranscriptUpdate,
)
from voxcribe.core.session import CaptureFactory, TranscriptionSession
from voxcribe.core.transcript import TranscriptManager
from voxcribe.transcription.engine import TranscriptionEngine
from voxcribe.transcription.language import LanguageTracker

logger = logging.getLogger(__name__)

UpdateCallback = Callable[[TranscriptUpdate], None]


class TranscriptionHarness:
    """Small driver for live and file checks."""

    def __init__(
        self,
        settings: Settings,
        engine: TranscriptionEngine,
        capture_factory: CaptureFactory | None = None,
    ) -> None:
        self._settings = settings
        self._engine = engine
        self._capture_factory = capture_factory

    def transcribe_samples(
        self,
        audio: np.ndarray,
        sample_rate: int | None = None,
        language: str | None = None,
    ) -> list[TranscriptUpdate]:
        """Chunk and transcribe already captured audio."""
        audio_settings = self._settings.audio
        rate = sample_rate or audio_settings.sample_rate
        chunker = AudioChunker(
            sample_rate=rate,
            chunk_seconds=audio_settings.chunk_seconds,
            overlap_seconds=audio_settings.overlap_seconds,
            max_pending_chunks=audio_settings.max_pending_chunks,
        )
        chunker.push(audio)
        chunks = chunker.drain()
        tail = chunker.flush()
        if tail is not None and tail.size:
            chunks.append(tail)
        chunker.close()

        tracker = LanguageTracker(
            language if language is not None else self._settings.transcription.language
        )
        transcript = TranscriptManager()
        updates: list[TranscriptUpdate] = []
        for sequence, chunk in enumerate(chunks):
            result = self._engine.transcribe(chunk, rate, language)
            if result.is_empty:
                continue
            detected = result.language or "unknown"
            effective = tracker.observe(detected, result.language_probability, chunk.size / rate)
            added = transcript.append(result.text, sequence=sequence, language=effective)
            if not added:
                continue
            updates.append(
                TranscriptUpdate(
                    session_id=0,
                    sequence=sequence,
                    text=added,
                    transcript=transcript.text,
                    language=effective,
                    language_probability=result.language_probability,
                    detected_language=detected,
                    audio_seconds=chunk.size / rate,
                    elapsed_seconds=result.elapsed_seconds,
                )
            )
        return updates

    def run(
        self,
        seconds: float | None = None,
        on_update: UpdateCallback | None = None,
    ) -> str:
        """Run a live session until ``seconds`` elapse or Ctrl+C is pressed.

        Returns the transcript. Raises the fatal session error (for example a
        model load failure) after the session has stopped.
        """
        session = TranscriptionSession(
            self._settings, self._engine, capture_factory=self._capture_factory
        )
        emit = on_update or _print_update
        unsubscribe = session.subscribe(_event_printer(emit))
        try:
            session.start()
            logger.info("listening; press Ctrl+C to stop")
            deadline = None if seconds is None else time.monotonic() + seconds
            while deadline is None or time.monotonic() < deadline:
                if session.state in (SessionState.FAILED, SessionState.STOPPED):
                    break
                time.sleep(0.05)
        finally:
            unsubscribe()
            session.stop()

        error = session.fatal_error
        if error is not None:
            raise error
        return session.transcript.text


def _event_printer(emit: UpdateCallback) -> Callable[[object], None]:
    def listener(event: object) -> None:
        if isinstance(event, TranscriptUpdate):
            emit(event)
        elif isinstance(event, (RecognitionError, SessionError)):
            print(f"error: {event.message}", file=sys.stderr, flush=True)
        elif isinstance(event, SessionStateChanged) and event.state is SessionState.FAILED:
            logger.warning("session %s failed: %s", event.session_id, event.reason)

    return listener


def _print_update(update: TranscriptUpdate) -> None:
    print(f"[{update.language}] {update.text}", flush=True)
