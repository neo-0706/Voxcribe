"""Opt-in checks with the real Faster-Whisper model.

These tests need a model download and real speech audio. They are skipped unless
VOXCRIBE_RUN_INTEGRATION=1 is set, so the default suite needs no network.

Run them with a local sample file::

    VOXCRIBE_RUN_INTEGRATION=1 VOXCRIBE_INTEGRATION_AUDIO_FA=fa.wav \
    VOXCRIBE_INTEGRATION_AUDIO_EN=en.wav VOXCRIBE_INTEGRATION_MODEL=tiny pytest -m integration
"""

import os

import pytest

from voxcribe.config.settings import Settings
from voxcribe.core.audio_io import read_wav
from voxcribe.transcription.engine import FasterWhisperEngine

RUN = os.environ.get("VOXCRIBE_RUN_INTEGRATION") == "1"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not RUN, reason="set VOXCRIBE_RUN_INTEGRATION=1 to run"),
]


@pytest.fixture(scope="module")
def engine():
    settings = Settings(
        transcription={"model_size": os.environ.get("VOXCRIBE_INTEGRATION_MODEL", "tiny")}
    )
    instance = FasterWhisperEngine(settings.transcription)
    instance.load()
    return instance


def _sample(env_name):
    path = os.environ.get(env_name)
    if not path:
        pytest.skip(f"{env_name} is not set")
    return read_wav(path)


def test_english_sample_is_transcribed(engine):
    audio, sample_rate = _sample("VOXCRIBE_INTEGRATION_AUDIO_EN")

    result = engine.transcribe(audio, sample_rate, language="en")

    assert result.language == "en"
    assert result.text.strip()


def test_persian_sample_is_transcribed(engine):
    audio, sample_rate = _sample("VOXCRIBE_INTEGRATION_AUDIO_FA")

    result = engine.transcribe(audio, sample_rate, language="fa")

    assert result.language == "fa"
    assert result.text.strip()


def test_automatic_language_detection(engine):
    audio, sample_rate = _sample("VOXCRIBE_INTEGRATION_AUDIO_EN")

    result = engine.transcribe(audio, sample_rate)

    assert result.language
    assert result.text.strip()
