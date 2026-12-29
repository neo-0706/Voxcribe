import pytest
from pydantic import ValidationError

from voxcribe.config.settings import AudioSettings, Settings, TranscriptionSettings


def test_defaults_are_sane():
    settings = Settings()
    assert settings.audio.sample_rate == 16_000
    assert settings.audio.block_size == 1_600
    assert settings.audio.chunk_size == 64_000
    assert settings.transcription.model_size == "small"
    assert settings.transcription.language is None
    assert settings.logging.level == "INFO"


def test_environment_overrides_nested_values(monkeypatch):
    monkeypatch.setenv("VOXCRIBE_AUDIO__CHUNK_SECONDS", "2.5")
    monkeypatch.setenv("VOXCRIBE_TRANSCRIPTION__MODEL_SIZE", "tiny")
    monkeypatch.setenv("VOXCRIBE_TRANSCRIPTION__LANGUAGE", "FA")
    monkeypatch.setenv("VOXCRIBE_LOGGING__FORMAT", "json")

    settings = Settings()

    assert settings.audio.chunk_size == 40_000
    assert settings.transcription.model_size == "tiny"
    assert settings.transcription.language == "fa"
    assert settings.logging.format == "json"


def test_language_must_be_supported():
    with pytest.raises(ValidationError):
        TranscriptionSettings(language="de")


def test_overlap_must_be_shorter_than_chunk():
    with pytest.raises(ValidationError, match="overlap_seconds"):
        AudioSettings(chunk_seconds=1.0, overlap_seconds=1.0)


def test_invalid_log_level_is_rejected():
    with pytest.raises(ValidationError):
        Settings(logging={"level": "loud"})


def test_recognition_context_and_silence_defaults():
    settings = TranscriptionSettings()
    assert settings.context_prompt is False
    assert settings.context_prompt_chars == 200
    assert settings.silence_rms_threshold == pytest.approx(0.0005)


def test_recognition_context_and_silence_are_validated():
    with pytest.raises(ValidationError):
        TranscriptionSettings(silence_rms_threshold=0.0)
    with pytest.raises(ValidationError):
        TranscriptionSettings(context_prompt_chars=-1)
    with pytest.raises(ValidationError):
        TranscriptionSettings(context_prompt_chars=5000)


def test_stop_timeout_defaults_and_bounds():
    assert Settings().stop_timeout_seconds == pytest.approx(30.0)
    assert Settings().logging.file is None
    with pytest.raises(ValidationError):
        Settings(stop_timeout_seconds=0.5)
    with pytest.raises(ValidationError):
        Settings(stop_timeout_seconds=1000)


def test_chunk_seconds_are_bounded():
    with pytest.raises(ValidationError):
        AudioSettings(chunk_seconds=0.1)
