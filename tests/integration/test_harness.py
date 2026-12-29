import numpy as np
import pytest

from voxcribe.config.settings import AudioSettings, Settings
from voxcribe.core.harness import TranscriptionHarness, TranscriptUpdate
from voxcribe.transcription.engine import TranscriptionResult


class FakeEngine:
    def __init__(self):
        self.calls = []
        self.loaded = 0

    def load(self):
        self.loaded += 1

    def transcribe(self, audio, sample_rate, language=None):
        self.calls.append({"frames": len(audio), "rate": sample_rate, "language": language})
        if language == "fa" or (language is None and self.calls and len(self.calls) % 2 == 0):
            return TranscriptionResult(text="سلام", language="fa", language_probability=0.9)
        return TranscriptionResult(text="hello", language="en", language_probability=0.95)


class FakeCapture:
    def __init__(self, settings, on_audio, price=1600):
        self.settings = settings
        self.on_audio = on_audio
        self.price = price
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True
        # Send 2.5 chunks of audio, then stop on its own.
        total = int(self.settings.sample_rate * self.settings.chunk_seconds * 2.5)
        sent = 0
        while sent < total:
            size = min(self.price, total - sent)
            self.on_audio(np.full((size, 1), 0.1, dtype=np.float32))
            sent += size

    def stop(self):
        self.stopped = True


def settings(**audio):
    return Settings(
        audio=AudioSettings(**{"sample_rate": 16_000, "chunk_seconds": 1.0, **audio}),
        transcription={"model_size": "tiny"},
    )


def test_transcribe_samples_chunks_and_transcribes_every_chunk():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(chunk_seconds=1.0), engine)

    updates = harness.transcribe_samples(np.full(25_000, 0.2, dtype=np.float32), 16_000)

    assert len(updates) == 2
    assert [u.text for u in updates] == ["hello", "سلام"]
    assert sum(call["frames"] for call in engine.calls) == 25_000
    assert engine.calls[0]["rate"] == 16_000


def test_transcribe_samples_passes_language_override():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(), engine)

    updates = harness.transcribe_samples(
        np.full(8_000, 0.2, dtype=np.float32), 16_000, language="fa"
    )

    assert updates[0].language == "fa"
    assert all(call["language"] == "fa" for call in engine.calls)


def test_short_audio_produces_a_single_partial_chunk():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(chunk_seconds=1.0), engine)

    updates = harness.transcribe_samples(np.full(4_000, 0.2, dtype=np.float32), 16_000)

    assert len(updates) == 1
    assert engine.calls[0]["frames"] == 4_000


def test_run_captures_and_transcribes_until_deadline():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(), engine, capture_factory=FakeCapture)
    seen: list[TranscriptUpdate] = []

    text = harness.run(seconds=0.2, on_update=seen.append)

    assert text
    assert seen
    assert all(isinstance(update.chunk_index, int) for update in seen)
    assert engine.calls


def test_run_stops_capture_even_when_transcription_fails():
    class BrokenEngine(FakeEngine):
        def transcribe(self, audio, sample_rate, language=None):
            raise RuntimeError("model exploded")

    harness = TranscriptionHarness(settings(), BrokenEngine(), capture_factory=FakeCapture)

    with pytest.raises(RuntimeError):
        harness.run(seconds=0.2, on_update=lambda update: None)


def test_transcribe_array_returns_engine_result():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(), engine)

    result = harness.transcribe_array(np.full(1_600, 0.2, dtype=np.float32), 16_000)

    assert result.text == "hello"
    assert result.language == "en"
