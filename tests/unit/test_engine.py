import numpy as np
import pytest

from voxcribe.config.settings import TranscriptionSettings
from voxcribe.transcription.engine import (
    FasterWhisperEngine,
    InferenceError,
    ModelLoadError,
)


class FakeSegment:
    def __init__(self, text, start, end):
        self.text = text
        self.start = start
        self.end = end


class FakeInfo:
    def __init__(self, language="en", probability=0.97, duration=2.0):
        self.language = language
        self.language_probability = probability
        self.duration = duration


class FakeModel:
    def __init__(self, segments=None, info=None, error=None):
        self.calls = []
        self.segments = segments or [FakeSegment(" hello world", 0.0, 1.5)]
        self.info = info or FakeInfo()
        self.error = error

    def transcribe(self, audio, language=None, beam_size=5, vad_filter=True, initial_prompt=None):
        self.calls.append(
            {
                "audio": audio,
                "language": language,
                "beam_size": beam_size,
                "vad_filter": vad_filter,
                "initial_prompt": initial_prompt,
            }
        )
        if self.error is not None:
            raise self.error
        return iter(self.segments), self.info


def make_engine(model=None, **settings):
    created = []

    def factory():
        if isinstance(model, Exception):
            raise model
        instance = model or FakeModel()
        created.append(instance)
        return instance

    engine = FasterWhisperEngine(TranscriptionSettings(**settings), model_factory=factory)
    return engine, created


def test_load_is_lazy_and_cached():
    engine, created = make_engine(model_size="tiny")
    assert not engine.is_loaded

    engine.load()
    engine.load()

    assert engine.is_loaded
    assert len(created) == 1


def test_load_failure_raises_model_load_error():
    engine, _ = make_engine(model=RuntimeError("no such model"))

    with pytest.raises(ModelLoadError):
        engine.load()
    assert not engine.is_loaded


def test_transcribe_returns_text_and_language_metadata():
    engine, _ = make_engine()

    result = engine.transcribe(np.zeros(32_000, dtype=np.float32) + 0.1, 16_000)

    assert result.text == "hello world"
    assert result.language == "en"
    assert result.language_probability == pytest.approx(0.97)
    assert result.duration_seconds == pytest.approx(2.0)
    assert result.segments[0].text == "hello world"


def test_automatic_detection_passes_none_language():
    model = FakeModel(info=FakeInfo(language="fa", probability=0.9))
    engine, _ = make_engine(model=model)

    result = engine.transcribe(np.full(16_000, 0.2, dtype=np.float32), 16_000)

    assert model.calls[0]["language"] is None
    assert result.language == "fa"


def test_explicit_language_overrides_configuration():
    model = FakeModel(info=FakeInfo(language="en"))
    engine, _ = make_engine(model=model, language="fa")

    engine.transcribe(np.full(16_000, 0.2, dtype=np.float32), 16_000, language="en")

    assert model.calls[0]["language"] == "en"


def test_configured_language_is_used_when_argument_is_none():
    model = FakeModel()
    engine, _ = make_engine(model=model, language="fa")

    engine.transcribe(np.full(16_000, 0.2, dtype=np.float32), 16_000)

    assert model.calls[0]["language"] == "fa"


def test_silent_audio_skips_the_model():
    model = FakeModel()
    engine, created = make_engine(model=model)

    result = engine.transcribe(np.zeros(16_000, dtype=np.float32), 16_000)

    assert result.is_empty
    assert result.language == "unknown"
    assert model.calls == []
    assert created == []


def test_empty_audio_is_rejected():
    engine, _ = make_engine()

    with pytest.raises(InferenceError):
        engine.transcribe(np.empty(0, dtype=np.float32), 16_000)


def test_invalid_sample_rate_is_rejected():
    engine, _ = make_engine()

    with pytest.raises(InferenceError):
        engine.transcribe(np.full(1600, 0.2, dtype=np.float32), 0)


def test_inference_failure_is_wrapped():
    engine, _ = make_engine(model=FakeModel(error=RuntimeError("ctranslate2 crashed")))

    with pytest.raises(InferenceError, match="transcription failed"):
        engine.transcribe(np.full(16_000, 0.2, dtype=np.float32), 16_000)


def test_initial_prompt_is_forwarded_as_context():
    model = FakeModel()
    engine, _ = make_engine(model=model)

    engine.transcribe(np.full(16_000, 0.2, dtype=np.float32), 16_000, prompt="earlier sentence")

    assert model.calls[0]["initial_prompt"] == "earlier sentence"


def test_no_prompt_is_sent_as_none():
    model = FakeModel()
    engine, _ = make_engine(model=model)

    engine.transcribe(np.full(16_000, 0.2, dtype=np.float32), 16_000)

    assert model.calls[0]["initial_prompt"] is None


def test_quiet_audio_is_skipped_without_a_model_call():
    model = FakeModel()
    engine, created = make_engine(model=model)

    result = engine.transcribe(np.full(16_000, 0.0003, dtype=np.float32), 16_000)

    assert result.is_empty
    assert model.calls == []
    assert created == []


def test_silence_threshold_is_configurable():
    model = FakeModel()
    engine, _ = make_engine(model=model, silence_rms_threshold=0.0001)

    engine.transcribe(np.full(16_000, 0.0003, dtype=np.float32), 16_000)

    assert len(model.calls) == 1


def test_integer_audio_is_accepted():
    model = FakeModel()
    engine, _ = make_engine(model=model)

    engine.transcribe(np.full(16_000, 8000, dtype=np.int16), 16_000)

    audio = model.calls[0]["audio"]
    assert audio.dtype == np.float32
    assert audio.max() <= 1.0
