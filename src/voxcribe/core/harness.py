"""Minimal development harness that connects capture, chunking and recognition.

This is not the live pipeline of Phase 2. It gives a small, testable path from
audio samples to text so that every layer can be checked now.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from voxcribe.audio.buffer import AudioChunker
from voxcribe.audio.capture import MicrophoneCapture
from voxcribe.config.settings import Settings
from voxcribe.transcription.engine import TranscriptionEngine, TranscriptionResult

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TranscriptUpdate:
    """One processed chunk of the developing transcript."""

    chunk_index: int
    text: str
    language: str
    language_probability: float


CaptureFactory = Callable[..., MicrophoneCapture]


class TranscriptionHarness:
    """Drive audio through the chunker and the recognition engine."""

    def __init__(
        self,
        settings: Settings,
        engine: TranscriptionEngine,
        capture_factory: CaptureFactory | None = None,
    ) -> None:
        self._settings = settings
        self._engine = engine
        self._capture_factory = capture_factory or MicrophoneCapture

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

        updates: list[TranscriptUpdate] = []
        for index, chunk in enumerate(chunks):
            updates.append(self._transcribe_chunk(index, chunk, rate, language))
        return updates

    def run(
        self,
        seconds: float | None = None,
        on_update: Callable[[TranscriptUpdate], None] | None = None,
    ) -> str:
        """Capture from the microphone, transcribe chunks and return the text."""
        audio_settings = self._settings.audio
        chunker = AudioChunker(
            sample_rate=audio_settings.sample_rate,
            chunk_seconds=audio_settings.chunk_seconds,
            overlap_seconds=audio_settings.overlap_seconds,
            max_pending_chunks=audio_settings.max_pending_chunks,
        )
        capture = self._capture_factory(audio_settings, chunker.push)
        emit = on_update or _print_update
        texts: list[str] = []
        deadline = None if seconds is None else time.monotonic() + seconds

        try:
            capture.start()
            while deadline is None or time.monotonic() < deadline:
                chunk = chunker.get(timeout=0.5)
                if chunk is None:
                    continue
                update = self._transcribe_chunk(len(texts), chunk, audio_settings.sample_rate, None)
                if update.text:
                    texts.append(update.text)
                    emit(update)
        finally:
            capture.stop()
            chunker.close()
            tail = chunker.flush()
            if tail is not None and tail.size:
                update = self._transcribe_chunk(len(texts), tail, audio_settings.sample_rate, None)
                if update.text:
                    texts.append(update.text)
                    emit(update)
        return " ".join(texts).strip()

    def _transcribe_chunk(
        self,
        index: int,
        chunk: np.ndarray,
        sample_rate: int,
        language: str | None,
    ) -> TranscriptUpdate:
        result = self.transcribe_array(chunk, sample_rate, language)
        return TranscriptUpdate(
            chunk_index=index,
            text=result.text,
            language=result.language,
            language_probability=result.language_probability,
        )

    def transcribe_array(
        self,
        audio: np.ndarray,
        sample_rate: int,
        language: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe one array and log a short diagnostic line."""
        result = self._engine.transcribe(audio, sample_rate, language)
        logger.debug(
            "chunk done: language=%s chars=%s empty=%s",
            result.language,
            len(result.text),
            result.is_empty,
        )
        return result


def _print_update(update: TranscriptUpdate) -> None:
    print(f"[{update.language}] {update.text}", flush=True)
