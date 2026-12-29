import numpy as np
import pytest

from voxcribe.config.settings import AudioSettings, Settings
from voxcribe.core.events import TranscriptUpdate
from voxcribe.core.harness import TranscriptionHarness
from voxcribe.transcription.engine import TranscriptionResult


class FakeEngine:
    def __init__(self, texts=("hello", "world")):
        self.calls = []
        self.loaded = 0
        self._texts = list(texts)

    def load(self):
        self.loaded += 1

    def transcribe(self, audio, sample_rate, language=None, prompt=None):
        index = len(self.calls)
        self.calls.append(
            {
                "frames": len(audio),
                "rate": sample_rate,
                "language": language,
                "prompt": prompt,
            }
        )
        if language == "fa":
            return TranscriptionResult(text="سلام", language="fa", language_probability=0.9)
        text = self._texts[index] if index < len(self._texts) else "more"
        return TranscriptionResult(text=text, language="en", language_probability=0.95)


class FakeCapture:
    def __init__(self, settings, on_audio, price=1600):
        self.settings = settings
        self.on_audio = on_audio
        self.price = price
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True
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
    harness = TranscriptionHarness(settings(), engine)

    updates = harness.transcribe_samples(np.full(25_000, 0.2, dtype=np.float32), 16_000)

    assert len(updates) == 2
    assert " ".join(update.text for update in updates) == "hello world"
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


def test_long_audio_is_not_dropped_by_the_bounded_queue():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(max_pending_chunks=1), engine)

    harness.transcribe_samples(np.full(16_000 * 6, 0.2, dtype=np.float32), 16_000)

    assert len(engine.calls) == 6
    assert sum(call["frames"] for call in engine.calls) == 16_000 * 6


def test_context_prompt_continues_across_chunks():
    engine = FakeEngine()
    harness = TranscriptionHarness(
        Settings(
            audio=AudioSettings(sample_rate=16_000, chunk_seconds=1.0),
            transcription={"model_size": "tiny", "context_prompt": True},
        ),
        engine,
    )

    harness.transcribe_samples(np.full(16_000 * 2, 0.2, dtype=np.float32), 16_000)

    assert engine.calls[0]["prompt"] is None
    assert engine.calls[1]["prompt"] == "hello"


def test_short_audio_produces_a_single_partial_chunk():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(), engine)

    updates = harness.transcribe_samples(np.full(4_000, 0.2, dtype=np.float32), 16_000)

    assert len(updates) == 1
    assert engine.calls[0]["frames"] == 4_000


def test_run_captures_and_transcribes_until_deadline():
    engine = FakeEngine()
    harness = TranscriptionHarness(settings(), engine, capture_factory=FakeCapture)
    seen: list[TranscriptUpdate] = []

    text = harness.run(seconds=0.3, on_update=seen.append)

    assert text
    assert seen
    assert all(isinstance(update.sequence, int) for update in seen)
    assert engine.calls


def test_run_survives_recognition_errors():
    class BrokenEngine(FakeEngine):
        def transcribe(self, audio, sample_rate, language=None, prompt=None):
            self.calls.append({})
            raise RuntimeError("model exploded")

    harness = TranscriptionHarness(settings(), BrokenEngine(), capture_factory=FakeCapture)

    text = harness.run(seconds=0.3, on_update=lambda update: None)

    assert text == ""


def test_run_raises_model_load_failure():
    class FailingEngine(FakeEngine):
        def load(self):
            raise RuntimeError("cannot load model")

    harness = TranscriptionHarness(settings(), FailingEngine(), capture_factory=FakeCapture)

    with pytest.raises(RuntimeError, match="cannot load model"):
        harness.run(seconds=0.2, on_update=lambda update: None)
