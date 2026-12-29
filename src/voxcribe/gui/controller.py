"""Bridge between the transcription pipeline and the Qt window.

The pipeline already runs capture and recognition on its own threads. This
controller adds only what the GUI needs:

- one :class:`TranscriptionSession` per recording, created here so the GUI layer
  never duplicates session logic;
- start and stop on a small background thread pool, because ``stop`` can wait
  for the worker;
- pipeline events arrive on worker threads and are re-emitted through a Qt
  signal, so every state and text change reaches the window on the main thread.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from voxcribe.config.settings import LANGUAGE_CHOICES, Settings
from voxcribe.core.events import (
    RecognitionError,
    RecognitionStarted,
    SessionError,
    SessionState,
    SessionStateChanged,
    TranscriptUpdate,
)
from voxcribe.core.session import CaptureFactory, TranscriptionSession
from voxcribe.gui.messages import (
    GENERIC_START_ERROR,
    describe_error,
    describe_event_error,
)
from voxcribe.gui.state import AppState, language_label
from voxcribe.transcription.engine import FasterWhisperEngine, TranscriptionEngine

logger = logging.getLogger(__name__)


class _Task(QRunnable):
    """Run one short call on the controller's single background thread."""

    def __init__(self, call: Callable[[], None]) -> None:
        super().__init__()
        self._call = call

    def run(self) -> None:
        try:
            self._call()
        except Exception:
            logger.exception("background session task failed")


class GuiController(QObject):
    """Own the session, expose plain Qt signals, and gate the controls."""

    state_changed = Signal(str)
    transcript_added = Signal(str, str)
    language_changed = Signal(str)
    processing_changed = Signal(bool)
    metrics_changed = Signal(float, int)
    message = Signal(str, bool)

    def __init__(
        self,
        settings: Settings,
        engine: TranscriptionEngine | None = None,
        capture_factory: CaptureFactory | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._owns_engine = engine is None
        self._engine = engine or FasterWhisperEngine(settings.transcription)
        self._capture_factory = capture_factory
        self._state = AppState.IDLE
        self._language = "unknown"
        self._pending_chunks = 0
        self._session: TranscriptionSession | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self._last_error: str | None = None
        self._error_visible = False
        self._closed = False

        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)

        self._event_received.connect(self._handle_event, Qt.ConnectionType.QueuedConnection)
        self._start_failed.connect(self._handle_start_failure, Qt.ConnectionType.QueuedConnection)

    # -- signals used internally from worker threads ---------------------------

    _event_received = Signal(object)
    _start_failed = Signal(object)

    # -- public API ------------------------------------------------------------

    @property
    def state(self) -> AppState:
        return self._state

    @property
    def language(self) -> str:
        return self._language

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def engine(self) -> TranscriptionEngine:
        return self._engine

    @property
    def owns_engine(self) -> bool:
        """True when the controller created the engine and may replace it."""
        return self._owns_engine

    def apply_recognition_settings(
        self,
        *,
        model_size: str | None = None,
        language: str | None = None,
    ) -> bool:
        """Change recognition settings for the next recording.

        Ignored while a recording is active. ``language`` accepts ``auto``, ``fa``
        or ``en``. A model change replaces the engine only when the controller
        created it, so an injected engine (tests, tools) stays in place.
        """
        if self._closed or self._state.is_active:
            return False
        changed = False
        if model_size is not None:
            normalized_model = model_size.strip()
            if normalized_model and normalized_model != self._settings.transcription.model_size:
                self._settings.transcription.model_size = normalized_model
                if self._owns_engine:
                    self._engine = FasterWhisperEngine(self._settings.transcription)
                changed = True
        if language is not None:
            normalized_language = language.strip().lower()
            if normalized_language in ("", "auto"):
                value: str | None = None
            elif normalized_language in LANGUAGE_CHOICES:
                value = normalized_language
            else:
                raise ValueError(f"unsupported language {language!r}")
            if value != self._settings.transcription.language:
                self._settings.transcription.language = value
                changed = True
        if changed:
            self.message.emit("Recognition settings apply to the next recording.", False)
        return True

    @property
    def session(self) -> TranscriptionSession | None:
        return self._session

    def start_recording(self) -> None:
        """Start a new session unless one is already active."""
        if self._closed or self._state.is_active:
            return
        session = TranscriptionSession(
            self._settings, self._engine, capture_factory=self._capture_factory
        )
        self._unsubscribe = session.subscribe(self._event_received.emit)
        self._session = session
        self._last_error = None
        self._error_visible = False
        self._set_pending(0)
        self._language = "unknown"
        self.language_changed.emit(self._language)
        self._set_state(AppState.INITIALIZING)
        self.message.emit("Starting the microphone and loading the speech model…", False)
        self._pool.start(_Task(self._start_session))

    def stop_recording(self) -> None:
        """Stop the active session without blocking the window."""
        if self._closed or not self._state.is_active:
            return
        self._set_pending(0)
        self._error_visible = False
        self._set_state(AppState.STOPPING)
        self.message.emit("Stopping and finishing the last audio…", False)
        session = self._session
        if session is None:
            self._set_state(AppState.IDLE)
            return
        self._pool.start(_Task(lambda: self._stop_session(session)))

    def clear_transcript(self) -> None:
        """Clear the transcript in the view and in the session manager."""
        if self._state.is_active:
            return
        session = self._session
        if session is not None:
            session.transcript.clear()
        self._language = "unknown"
        self.language_changed.emit(self._language)
        self._error_visible = False
        self.message.emit("Transcript cleared.", False)

    def shutdown(self) -> None:
        """Stop any recording and wait for background tasks before closing."""
        if self._closed:
            return
        self._closed = True
        self._pool.waitForDone(5000)
        session = self._session
        if session is not None and session.state in (
            SessionState.STARTING,
            SessionState.RUNNING,
            SessionState.STOPPING,
        ):
            try:
                session.stop(drain=False, timeout=5.0, reason="application closing")
            except Exception:
                logger.exception("error while stopping the session at shutdown")
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self._pool.clear()
        self._pool.waitForDone(5000)
        self._set_pending(0)

    # -- background tasks ------------------------------------------------------

    def _start_session(self) -> None:
        session = self._session
        if session is None:
            return
        try:
            session.start()
        except Exception as exc:
            logger.error("session could not start: %s", exc)
            self._start_failed.emit(exc)

    def _stop_session(self, session: TranscriptionSession) -> None:
        try:
            session.stop()
        except Exception:
            logger.exception("error while stopping the session")
            self._event_received.emit(
                SessionStateChanged(session.session_id, SessionState.STOPPED, reason="stop failed")
            )

    # -- main-thread event handling -------------------------------------------

    def _handle_start_failure(self, exc: object) -> None:
        self._last_error = describe_error(exc) if isinstance(exc, BaseException) else None
        self._error_visible = True
        self._set_pending(0)
        self._set_state(AppState.ERROR)
        self.message.emit(self._last_error or GENERIC_START_ERROR, True)

    def _handle_event(self, event: object) -> None:
        if isinstance(event, SessionStateChanged):
            self._handle_state(event)
        elif isinstance(event, RecognitionStarted):
            self._set_pending(self._pending_chunks + 1)
        elif isinstance(event, TranscriptUpdate):
            self._set_pending(max(0, self._pending_chunks - 1))
            self.transcript_added.emit(event.text, event.language)
            self.metrics_changed.emit(event.backlog_seconds, event.queue_depth)
            if event.language != self._language:
                self._language = event.language
                self.language_changed.emit(self._language)
            if event.dropped_chunks:
                self.message.emit(
                    "The computer could not keep up, so some audio was skipped.", True
                )
        elif isinstance(event, RecognitionError):
            self._set_pending(max(0, self._pending_chunks - 1))
            self._error_visible = True
            self.message.emit(
                "One part of the audio could not be recognized. Recording continues.", True
            )
        elif isinstance(event, SessionError):
            self._last_error = describe_event_error(event.error_type, event.message)
            self._error_visible = True
            self.message.emit(self._last_error, True)

    def _handle_state(self, event: SessionStateChanged) -> None:
        state = event.state
        if state is SessionState.STARTING:
            self._set_state(AppState.INITIALIZING)
        elif state is SessionState.RUNNING:
            self._set_state(AppState.PROCESSING if self._pending_chunks > 0 else AppState.RECORDING)
            if not self._error_visible:
                self.message.emit("Recording. Speak now.", False)
        elif state is SessionState.STOPPING:
            self._set_state(AppState.STOPPING)
        elif state is SessionState.STOPPED:
            self._set_pending(0)
            self._error_visible = False
            self.metrics_changed.emit(0.0, 0)
            self._set_state(AppState.IDLE)
            session = self._session
            if session is not None and session.incomplete_audio:
                self.message.emit(
                    "Stopped, but the last queued audio was not transcribed because the "
                    "model was too slow. A smaller model gives a faster stop.",
                    True,
                )
            else:
                self.message.emit("Stopped. The transcript is ready to copy.", False)
        elif state is SessionState.FAILED:
            self._set_pending(0)
            self._set_state(AppState.ERROR)
            self.message.emit(
                self._last_error or "Recording stopped because of an error. See the log.",
                True,
            )

    # -- state helpers ---------------------------------------------------------

    def _set_state(self, state: AppState) -> None:
        if state is not self._state:
            self._state = state
            self.state_changed.emit(state.value)

    def _set_pending(self, count: int) -> None:
        had_work = self._pending_chunks > 0
        self._pending_chunks = count
        has_work = count > 0
        if has_work != had_work:
            self.processing_changed.emit(has_work)
        if self._state is AppState.RECORDING and has_work:
            self._set_state(AppState.PROCESSING)
        elif self._state is AppState.PROCESSING and not has_work:
            self._set_state(AppState.RECORDING)

    def describe_language(self) -> str:
        """Label used by the window for the detected language."""
        return language_label(self._language)
