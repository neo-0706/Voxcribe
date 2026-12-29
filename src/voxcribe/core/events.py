"""Events for the live transcription pipeline.

The application layer (and later the PySide6 window) subscribes to these
events. Events carry plain data only, so listeners never import Faster-Whisper
or sounddevice types.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class SessionState(StrEnum):
    """Lifecycle state of a transcription session."""

    IDLE = "idle"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass(frozen=True)
class SessionStateChanged:
    """The session changed state."""

    session_id: int
    state: SessionState
    reason: str | None = None


@dataclass(frozen=True)
class RecognitionStarted:
    """The worker started processing one chunk."""

    session_id: int
    sequence: int
    audio_seconds: float


@dataclass(frozen=True)
class TranscriptUpdate:
    """Committed text from one chunk.

    ``text`` is what this chunk added after boundary de-duplication.
    ``transcript`` is the complete transcript so far. ``language`` is the
    stabilized language; ``detected_language`` is the raw model detection for
    this chunk; ``language_certain`` is false until the language is locked.
    ``queue_depth`` and ``backlog_seconds`` are diagnostics, separate from the
    transcript text.
    """

    session_id: int
    sequence: int
    text: str
    transcript: str
    language: str
    language_probability: float = 0.0
    detected_language: str = ""
    audio_seconds: float = 0.0
    elapsed_seconds: float = 0.0
    provisional: bool = False
    dropped_chunks: int = 0
    language_certain: bool = False
    queue_depth: int = 0
    backlog_seconds: float = 0.0


@dataclass(frozen=True)
class RecognitionError:
    """One chunk failed recognition. The session continues with later chunks."""

    session_id: int
    sequence: int | None
    error_type: str
    message: str


@dataclass(frozen=True)
class SessionError:
    """The session hit a fatal error, for example a model load failure."""

    session_id: int
    error_type: str
    message: str


TranscriptionEvent = (
    SessionStateChanged | RecognitionStarted | TranscriptUpdate | RecognitionError | SessionError
)

Listener = Callable[[Any], None]


class EventBus:
    """Thread-safe publish/subscribe for pipeline events.

    Listeners are called on the thread that emits the event: the session thread
    for state changes and the worker thread for recognition updates. A listener
    that raises is logged and ignored; it never stops the pipeline.

    The GUI phase must move events to the Qt main thread with a queued signal.
    """

    def __init__(self) -> None:
        self._listeners: list[Listener] = []
        self._lock = threading.Lock()

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Register a listener and return a function that removes it."""
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            self.unsubscribe(listener)

        return unsubscribe

    def unsubscribe(self, listener: Listener) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def clear(self) -> None:
        with self._lock:
            self._listeners.clear()

    def emit(self, event: TranscriptionEvent) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                logger.exception("event listener failed for %s", type(event).__name__)
