"""Live pipeline checks with the real chunker, session and worker.

The microphone and the Whisper model are fakes, so these tests need no hardware
and no network.
"""

import threading
import time

import numpy as np

from voxcribe.config.settings import AudioSettings, Settings
from voxcribe.core.events import TranscriptUpdate
from voxcribe.core.session import TranscriptionSession
from voxcribe.transcription.engine import TranscriptionResult

SAMPLE_RATE = 8000


class FakeEngine:
    """Return scripted results in order."""

    def __init__(self, results):
        self._results = list(results)
        self.calls = 0
        self.loaded = 0

    def load(self):
        self.loaded += 1

    def transcribe(self, audio, sample_rate, language=None, prompt=None):
        index = self.calls
        self.calls += 1
        if index < len(self._results):
            return self._results[index]
        return TranscriptionResult(text="", language="en")


class StreamingCapture:
    """Send one second of audio per chunk from a background thread."""

    def __init__(self, settings, on_audio, chunks=3, interval=0.01):
        self.settings = settings
        self.on_audio = on_audio
        self.chunks = chunks
        self.interval = interval
        self.stopped = False
        self._thread: threading.Thread | None = None

    def start(self):
        self._thread = threading.Thread(target=self._stream, daemon=True)
        self._thread.start()

    def _stream(self):
        for _ in range(self.chunks):
            if self.stopped:
                return
            self.on_audio(np.full(SAMPLE_RATE, 0.1, dtype=np.float32))
            time.sleep(self.interval)

    def stop(self):
        self.stopped = True
        if self._thread is not None:
            self._thread.join(2)


def settings(**audio):
    return Settings(
        audio=AudioSettings(**{"sample_rate": SAMPLE_RATE, "chunk_seconds": 1.0, **audio}),
        transcription={"model_size": "tiny"},
    )


def wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_pipeline_emits_ordered_incremental_updates():
    results = [
        TranscriptionResult(text="hello there", language="en", language_probability=0.95),
        TranscriptionResult(text="general kenobi", language="en", language_probability=0.95),
        TranscriptionResult(text="you are a bold one", language="en", language_probability=0.95),
    ]
    engine = FakeEngine(results)
    captures: list[StreamingCapture] = []

    def factory(audio_settings, on_audio):
        capture = StreamingCapture(audio_settings, on_audio, chunks=3)
        captures.append(capture)
        return capture

    session = TranscriptionSession(settings(), engine, capture_factory=factory)
    updates: list[TranscriptUpdate] = []
    session.subscribe(
        lambda event: updates.append(event) if isinstance(event, TranscriptUpdate) else None
    )

    session.start()
    assert wait_for(lambda: len(updates) == 3)
    session.stop()

    assert [update.sequence for update in updates] == [0, 1, 2]
    assert updates[-1].transcript == "hello there general kenobi you are a bold one"
    assert session.transcript.text == updates[-1].transcript
    assert captures[0].stopped
    assert engine.loaded == 1


def test_pipeline_reports_persian_language_and_keeps_it_stable():
    results = [
        TranscriptionResult(text="سلام دنیا", language="fa", language_probability=0.93),
        TranscriptionResult(text="حال شما خوب است", language="fa", language_probability=0.9),
    ]
    engine = FakeEngine(results)

    def factory(audio_settings, on_audio):
        return StreamingCapture(audio_settings, on_audio, chunks=2)

    session = TranscriptionSession(settings(), engine, capture_factory=factory)
    updates: list[TranscriptUpdate] = []
    session.subscribe(
        lambda event: updates.append(event) if isinstance(event, TranscriptUpdate) else None
    )

    session.start()
    assert wait_for(lambda: len(updates) == 2)
    session.stop()

    assert all(update.language == "fa" for update in updates)
    assert updates[0].detected_language == "fa"
    assert session.transcript.text == "سلام دنیا حال شما خوب است"
    assert session.language == "fa"


def test_language_switch_needs_two_agreeing_chunks():
    results = [
        TranscriptionResult(text="hello", language="en", language_probability=0.9),
        TranscriptionResult(text="salam", language="fa", language_probability=0.9),
        TranscriptionResult(text="donya", language="fa", language_probability=0.9),
    ]
    engine = FakeEngine(results)

    def factory(audio_settings, on_audio):
        return StreamingCapture(audio_settings, on_audio, chunks=3)

    session = TranscriptionSession(settings(), engine, capture_factory=factory)
    updates: list[TranscriptUpdate] = []
    session.subscribe(
        lambda event: updates.append(event) if isinstance(event, TranscriptUpdate) else None
    )

    session.start()
    assert wait_for(lambda: len(updates) == 3)
    session.stop()

    assert [update.language for update in updates] == ["en", "en", "fa"]
    assert [update.detected_language for update in updates] == ["en", "fa", "fa"]


def test_overlapping_chunks_do_not_duplicate_boundary_words():
    results = [
        TranscriptionResult(text="the quick brown fox", language="en", language_probability=0.9),
        TranscriptionResult(text="brown fox jumps over", language="en", language_probability=0.9),
    ]
    engine = FakeEngine(results)

    def factory(audio_settings, on_audio):
        return StreamingCapture(audio_settings, on_audio, chunks=2)

    session = TranscriptionSession(settings(overlap_seconds=0.5), engine, capture_factory=factory)
    session.start()
    assert wait_for(lambda: session.transcript.text == "the quick brown fox jumps over")
    session.stop()

    assert session.transcript.text == "the quick brown fox jumps over"
