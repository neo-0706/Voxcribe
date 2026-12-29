"""Transcription session: capture, chunking, worker and transcript lifecycle.

A session owns exactly one capture stream and one recognition worker. Start and
stop are guarded so that two sessions cannot run at the same time by accident.

Stop policy (documented in README):

- ``drain=True`` (default) stops capture, adds the buffered tail as the final
  chunk, and lets the worker finish every queued chunk before it exits.
- ``drain=False`` stops capture and discards queued audio. The chunk already in
  progress finishes, then the worker exits.

No thread is killed. ``stop`` joins the worker and releases the audio stream.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, Protocol

from voxcribe.audio.buffer import AudioChunker
from voxcribe.audio.capture import MicrophoneCapture
from voxcribe.config.settings import Settings
from voxcribe.core.events import (
    EventBus,
    Listener,
    RecognitionError,
    SessionError,
    SessionState,
    SessionStateChanged,
)
from voxcribe.core.transcript import TranscriptManager
from voxcribe.core.worker import RecognitionWorker
from voxcribe.transcription.engine import TranscriptionEngine
from voxcribe.transcription.language import LanguageTracker

logger = logging.getLogger(__name__)


class SessionStateError(RuntimeError):
    """A session operation is not valid in the current state."""


class CaptureLike(Protocol):
    """Minimal capture interface used by a session. Tests provide a fake."""

    def start(self) -> None: ...

    def stop(self) -> None: ...


CaptureFactory = Callable[[Any, Callable[[Any], None]], CaptureLike]


class TranscriptionSession:
    """Run one live transcription session.

    Typical use::

        session = TranscriptionSession(settings, engine)
        unsubscribe = session.subscribe(print_event)
        session.start()
        ...
        session.stop()
        print(session.transcript.text)
    """

    def __init__(
        self,
        settings: Settings,
        engine: TranscriptionEngine,
        capture_factory: CaptureFactory | None = None,
    ) -> None:
        self._settings = settings
        self._engine = engine
        self._capture_factory = capture_factory or MicrophoneCapture
        self._bus = EventBus()
        self._lock = threading.RLock()
        self._state = SessionState.IDLE
        self._session_id = 0
        self._transcript = TranscriptManager()
        self._capture: CaptureLike | None = None
        self._chunker: AudioChunker | None = None
        self._worker: RecognitionWorker | None = None
        self._tracker: LanguageTracker | None = None
        self._fatal_error: BaseException | None = None
        self._last_dropped_chunks = 0
        self._incomplete_audio = False

    # -- state -----------------------------------------------------------------

    @property
    def state(self) -> SessionState:
        with self._lock:
            return self._state

    @property
    def session_id(self) -> int:
        with self._lock:
            return self._session_id

    @property
    def transcript(self) -> TranscriptManager:
        with self._lock:
            return self._transcript

    @property
    def language(self) -> str:
        with self._lock:
            tracker = self._tracker
        return tracker.current if tracker is not None else "unknown"

    @property
    def dropped_chunks(self) -> int:
        with self._lock:
            chunker = self._chunker
            if chunker is not None:
                return chunker.dropped_chunks
            return self._last_dropped_chunks

    @property
    def fatal_error(self) -> BaseException | None:
        with self._lock:
            return self._fatal_error

    @property
    def incomplete_audio(self) -> bool:
        """True when a stop had to abandon audio that was still queued."""
        with self._lock:
            return self._incomplete_audio

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Subscribe to pipeline events. Returns an unsubscribe function."""
        return self._bus.subscribe(listener)

    # -- lifecycle -------------------------------------------------------------

    def start(self) -> None:
        """Start capture and the recognition worker.

        Raises :class:`SessionStateError` when a session is already active.
        Raises the capture error (for example ``DeviceError``) when audio
        cannot start; the session then ends in the ``failed`` state.
        """
        settings = self._settings
        audio = settings.audio
        transcription = settings.transcription

        with self._lock:
            if self._state in (
                SessionState.STARTING,
                SessionState.RUNNING,
                SessionState.STOPPING,
            ):
                raise SessionStateError(f"a session is already {self._state.value}")

            self._session_id += 1
            session_id = self._session_id
            self._fatal_error = None
            self._incomplete_audio = False
            self._transcript = TranscriptManager()
            self._last_dropped_chunks = 0
            self._tracker = LanguageTracker(
                transcription.language,
                min_probability=transcription.language_min_probability,
                min_chunk_seconds=transcription.language_min_chunk_seconds,
                switch_confirmations=transcription.language_switch_confirmations,
            )
            chunker = AudioChunker(
                sample_rate=audio.sample_rate,
                chunk_seconds=audio.chunk_seconds,
                overlap_seconds=audio.overlap_seconds,
                max_pending_chunks=audio.max_pending_chunks,
            )
            worker = RecognitionWorker(
                session_id=session_id,
                chunker=chunker,
                engine=self._engine,
                bus=self._bus,
                settings=settings,
                transcript=self._transcript,
                language_tracker=self._tracker,
                sample_rate=audio.sample_rate,
                on_fatal=self._handle_worker_fatal,
            )
            capture = self._capture_factory(audio, chunker.push)

            self._chunker = chunker
            self._worker = worker
            self._capture = capture
            self._state = SessionState.STARTING
            self._bus.emit(SessionStateChanged(session_id, SessionState.STARTING))

            try:
                capture.start()
            except Exception as exc:
                logger.error("audio capture failed to start: %s", exc)
                self._capture = None
                self._worker = None
                self._chunker = None
                self._fatal_error = exc
                self._state = SessionState.FAILED
                chunker.close(discard_pending=True)
                self._bus.emit(SessionError(session_id, type(exc).__name__, str(exc)))
                self._bus.emit(
                    SessionStateChanged(
                        session_id, SessionState.FAILED, reason=f"capture failed: {exc}"
                    )
                )
                raise

            worker.start()
            self._state = SessionState.RUNNING
            self._bus.emit(SessionStateChanged(session_id, SessionState.RUNNING))
            logger.info(
                "session %s started (chunk=%.1fs, model=%s, language=%s)",
                session_id,
                audio.chunk_seconds,
                transcription.model_size,
                transcription.language or "auto",
            )

    def stop(
        self,
        timeout: float | None = None,
        drain: bool = True,
        reason: str = "user",
    ) -> None:
        """Stop capture, finish or discard queued audio, and join the worker.

        ``timeout`` defaults to ``settings.stop_timeout_seconds``. When the
        worker is still busy after that limit, queued audio is abandoned and
        :attr:`incomplete_audio` becomes true.

        Safe to call more than once and safe to call before ``start``.
        """
        if timeout is None:
            timeout = self._settings.stop_timeout_seconds
        with self._lock:
            state = self._state
            if state in (SessionState.IDLE, SessionState.STOPPED):
                return
            if state is SessionState.STOPPING:
                logger.debug("stop ignored; session is already stopping")
                return
            session_id = self._session_id
            capture = self._capture
            chunker = self._chunker
            worker = self._worker
            self._capture = None
            failed = state is SessionState.FAILED
            if not failed:
                self._state = SessionState.STOPPING
                self._bus.emit(
                    SessionStateChanged(session_id, SessionState.STOPPING, reason=reason)
                )

        if capture is not None:
            try:
                capture.stop()
            except Exception as exc:
                logger.warning("error while stopping capture: %s", exc)

        if chunker is not None:
            if drain:
                self._push_tail_and_close(chunker)
            else:
                chunker.close(discard_pending=True)

        if worker is not None:
            stopped = worker.join(timeout)
            if not stopped:
                logger.warning(
                    "recognition worker still busy after %.1fs; abandoning queued audio", timeout
                )
                worker.request_abort()
                stopped = worker.join(min(5.0, max(0.1, timeout)))
            if stopped:
                logger.debug("recognition worker stopped")
            else:
                # Python cannot interrupt a running inference call. The thread is a
                # daemon and exits after the current chunk.
                logger.error("recognition worker did not stop; it exits after the current chunk")
                with self._lock:
                    self._incomplete_audio = True

        with self._lock:
            if chunker is not None:
                self._last_dropped_chunks = chunker.dropped_chunks
            self._worker = None
            self._chunker = None
            if failed:
                return
            self._state = SessionState.STOPPED

        self._bus.emit(SessionStateChanged(session_id, SessionState.STOPPED, reason=reason))
        logger.info("session %s stopped (chunks dropped=%s)", session_id, self.dropped_chunks)

    def _push_tail_and_close(self, chunker: AudioChunker) -> None:
        tail = chunker.flush()
        if tail is not None and tail.size:
            chunker.push(tail)
        chunker.close()

    def _handle_worker_fatal(self, exc: BaseException) -> None:
        """Called from the worker thread when the model cannot be loaded."""
        with self._lock:
            if self._state not in (SessionState.STARTING, SessionState.RUNNING):
                return
            session_id = self._session_id
            capture = self._capture
            chunker = self._chunker
            self._capture = None
            self._fatal_error = exc
            self._state = SessionState.FAILED

        if capture is not None:
            try:
                capture.stop()
            except Exception as stop_exc:
                logger.warning("error while stopping capture after failure: %s", stop_exc)
        if chunker is not None:
            chunker.close(discard_pending=True)
        self._bus.emit(
            SessionStateChanged(session_id, SessionState.FAILED, reason=f"worker failed: {exc}")
        )

    # -- test and GUI helpers --------------------------------------------------

    def wait_for_state(self, state: SessionState, timeout: float = 5.0) -> bool:
        """Block until the session reaches ``state``. Returns True on success."""
        done = threading.Event()

        def listener(event: object) -> None:
            if isinstance(event, SessionStateChanged) and event.state is state:
                done.set()

        unsubscribe = self._bus.subscribe(listener)
        try:
            if self.state is state:
                return True
            return done.wait(timeout)
        finally:
            unsubscribe()


__all__ = [
    "CaptureFactory",
    "CaptureLike",
    "RecognitionError",
    "SessionError",
    "SessionState",
    "SessionStateError",
    "TranscriptionSession",
]
