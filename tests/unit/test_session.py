import threading
import time

import numpy as np
import pytest

from voxcribe.audio.capture import DeviceError
from voxcribe.config.settings import AudioSettings, Settings
from voxcribe.core.events import (
    RecognitionError,
    SessionError,
    SessionState,
    SessionStateChanged,
    TranscriptUpdate,
)
from voxcribe.core.session import SessionStateError, TranscriptionSession
from voxcribe.transcription.engine import ModelLoadError, TranscriptionResult

SAMPLE_RATE = 8000


class FakeEngine:
    def __init__(self, results=None, load_error=None, error_after=None):
        self._results = list(results or [])
        self._load_error = load_error
        self._error_after = error_after
        self.load_calls = 0
        self.calls = 0

    def load(self):
        self.load_calls += 1
        if self._load_error is not None:
            raise self._load_error

    def transcribe(self, audio, sample_rate, language=None, prompt=None):
        index = self.calls
        self.calls += 1
        if self._error_after is not None and index >= self._error_after:
            raise RuntimeError("recognition exploded")
        if index < len(self._results):
            return self._results[index]
        return TranscriptionResult(text=f"chunk {index}", language="en", language_probability=0.9)


class FakeCapture:
    def __init__(self, settings, on_audio, chunks=1, start_error=None):
        self.settings = settings
        self.on_audio = on_audio
        self.chunks = chunks
        self.start_error = start_error
        self.started = False
        self.stopped = False

    def start(self):
        if self.start_error is not None:
            raise self.start_error
        self.started = True
        for _ in range(self.chunks):
            self.on_audio(np.full(SAMPLE_RATE, 0.1, dtype=np.float32))

    def stop(self):
        self.stopped = True


def make_settings(**audio):
    return Settings(
        audio=AudioSettings(**{"sample_rate": SAMPLE_RATE, "chunk_seconds": 1.0, **audio}),
        transcription={"model_size": "tiny"},
    )


def make_session(engine, settings=None, chunks=1, start_error=None):
    captures: list[FakeCapture] = []
    events: list[object] = []

    def factory(audio_settings, on_audio):
        capture = FakeCapture(audio_settings, on_audio, chunks=chunks, start_error=start_error)
        captures.append(capture)
        return capture

    session = TranscriptionSession(settings or make_settings(), engine, capture_factory=factory)
    session.subscribe(events.append)
    return session, captures, events


def states(events):
    return [event.state for event in events if isinstance(event, SessionStateChanged)]


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_session_starts_transcribes_and_stops():
    engine = FakeEngine()
    session, captures, events = make_session(engine, chunks=2)

    session.start()
    assert session.state is SessionState.RUNNING
    assert session.wait_for_state(SessionState.RUNNING, timeout=1)
    session.stop()

    capture = captures[0]
    assert capture.started and capture.stopped
    assert session.state is SessionState.STOPPED
    assert session.transcript.text == "chunk 0 chunk 1"
    assert states(events) == [
        SessionState.STARTING,
        SessionState.RUNNING,
        SessionState.STOPPING,
        SessionState.STOPPED,
    ]
    assert engine.load_calls == 1


def test_second_start_is_rejected():
    session, _, _ = make_session(FakeEngine())
    session.start()

    with pytest.raises(SessionStateError):
        session.start()

    session.stop()


def test_stop_before_start_and_repeated_stop_are_safe():
    session, _, events = make_session(FakeEngine())

    session.stop()
    session.start()
    session.stop()
    session.stop()

    assert session.state is SessionState.STOPPED
    assert states(events).count(SessionState.STOPPED) == 1
    assert states(events).count(SessionState.STOPPING) == 1


def test_capture_failure_fails_the_session():
    engine = FakeEngine()
    session, captures, events = make_session(engine, start_error=DeviceError("no microphone"))

    with pytest.raises(DeviceError):
        session.start()

    assert session.state is SessionState.FAILED
    assert session.fatal_error is not None
    assert captures[0].started is False
    assert states(events) == [SessionState.STARTING, SessionState.FAILED]
    assert any(isinstance(event, SessionError) for event in events)

    session.stop()
    assert session.state is SessionState.FAILED


def test_model_load_failure_stops_capture_and_fails_session():
    engine = FakeEngine(load_error=ModelLoadError("bad model"))
    session, captures, events = make_session(engine, chunks=1)

    session.start()
    assert session.wait_for_state(SessionState.FAILED, timeout=5)

    assert captures[0].stopped
    assert isinstance(session.fatal_error, ModelLoadError)
    assert any(isinstance(event, SessionError) for event in events)
    assert SessionState.FAILED in states(events)
    assert not any(isinstance(event, TranscriptUpdate) for event in events)

    session.stop()
    assert session.state is SessionState.FAILED


def test_recognition_error_is_surfaced_and_session_continues():
    engine = FakeEngine(error_after=1)
    session, _, events = make_session(engine, chunks=3)

    session.start()
    session.stop()

    assert session.state is SessionState.STOPPED
    errors = [event for event in events if isinstance(event, RecognitionError)]
    assert len(errors) == 2
    assert errors[0].error_type == "RuntimeError"
    assert session.transcript.text == "chunk 0"


def test_stop_drains_queued_audio_by_default():
    engine = FakeEngine()
    session, _, _ = make_session(engine, chunks=4)

    session.start()
    session.stop()

    assert session.transcript.text == "chunk 0 chunk 1 chunk 2 chunk 3"
    assert session.dropped_chunks == 0


def test_stop_without_drain_discards_pending_audio():
    class GatedEngine(FakeEngine):
        def __init__(self):
            super().__init__()
            self.entered = threading.Event()
            self.release = threading.Event()

        def transcribe(self, audio, sample_rate, language=None, prompt=None):
            self.entered.set()
            self.release.wait(5)
            return TranscriptionResult(text="only chunk", language="en", language_probability=0.9)

    gated = GatedEngine()
    session, captures, _ = make_session(gated, chunks=3)
    session.start()
    assert gated.entered.wait(5)

    stopper = threading.Thread(
        target=lambda: session.stop(drain=False, timeout=5), name="test-stopper"
    )
    stopper.start()
    assert wait_until(lambda: session.state is SessionState.STOPPING)
    assert wait_until(lambda: captures[0].stopped)
    time.sleep(0.05)
    gated.release.set()
    stopper.join(5)

    assert not stopper.is_alive()
    assert session.state is SessionState.STOPPED
    assert session.transcript.text == "only chunk"


def test_stop_timeout_abandons_queued_audio():
    class SlowEngine(FakeEngine):
        def transcribe(self, audio, sample_rate, language=None, prompt=None):
            time.sleep(0.2)
            return super().transcribe(audio, sample_rate, language)

    engine = SlowEngine()
    session, _, _ = make_session(engine, chunks=10)

    session.start()
    session.stop(timeout=0.05)

    assert session.state is SessionState.STOPPED
    assert engine.calls < 10
    assert session.incomplete_audio is True


def test_stop_marks_abandoned_audio_as_incomplete():
    class HangingEngine(FakeEngine):
        def __init__(self):
            super().__init__()
            self.entered = threading.Event()
            self.release = threading.Event()

        def transcribe(self, audio, sample_rate, language=None, prompt=None):
            self.entered.set()
            self.release.wait(5)
            return super().transcribe(audio, sample_rate, language)

    engine = HangingEngine()
    session, _, _ = make_session(engine, chunks=3)

    session.start()
    assert engine.entered.wait(5)
    session.stop(timeout=0.05)

    assert session.state is SessionState.STOPPED
    assert session.incomplete_audio is True
    engine.release.set()


def test_complete_stop_is_not_marked_incomplete():
    session, _, _ = make_session(FakeEngine(), chunks=2)

    session.start()
    session.stop()

    assert session.incomplete_audio is False


def test_queue_overflow_is_counted_and_capture_is_not_blocked():
    engine = FakeEngine()
    session, captures, _ = make_session(
        engine, settings=make_settings(max_pending_chunks=1), chunks=5
    )

    started = time.monotonic()
    session.start()
    elapsed = time.monotonic() - started
    session.stop()

    assert elapsed < 5
    assert captures[0].started
    assert session.dropped_chunks == 4
    assert session.transcript.text == "chunk 0"


def test_language_metadata_reaches_events():
    results = [
        TranscriptionResult(text="salam", language="fa", language_probability=0.91),
        TranscriptionResult(text="donya", language="fa", language_probability=0.93),
    ]
    session, _, events = make_session(FakeEngine(results=results), chunks=2)

    session.start()
    session.stop()

    updates = [event for event in events if isinstance(event, TranscriptUpdate)]
    assert [update.language for update in updates] == ["fa", "fa"]
    assert [update.detected_language for update in updates] == ["fa", "fa"]
    assert updates[0].language_probability == 0.91
    assert session.language == "fa"


def test_transcript_stays_available_after_stop():
    session, _, _ = make_session(FakeEngine(), chunks=2)

    session.start()
    session.stop()

    assert session.transcript.text == "chunk 0 chunk 1"
    assert len(session.transcript.segments) == 2


def test_fresh_session_resets_transcript():
    session, _, _ = make_session(FakeEngine(), chunks=1)
    session.start()
    session.stop()
    first = session.transcript.text

    session.start()
    session.stop()

    assert first == "chunk 0"
    # A new session starts a new transcript; the fake engine keeps counting calls.
    assert session.transcript.text == "chunk 1"
