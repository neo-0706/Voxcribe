import numpy as np
import pytest

from voxcribe.audio.processing import is_silent, prepare_audio


def test_float_input_is_normalised_to_float32():
    audio = prepare_audio([0.0, 0.5, -0.5])
    assert audio.dtype == np.float32
    assert audio.ndim == 1
    assert audio.flags["C_CONTIGUOUS"]


def test_integer_input_is_scaled():
    audio = prepare_audio(np.array([0, 16384, -32768], dtype=np.int16))
    assert audio[0] == pytest.approx(0.0)
    assert audio[1] == pytest.approx(0.5, abs=1e-4)
    assert audio[2] == pytest.approx(-1.0, abs=1e-4)


def test_channels_are_mixed_to_mono():
    stereo = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    audio = prepare_audio(stereo)
    assert audio.shape == (2,)
    assert audio[0] == pytest.approx(0.5)


def test_values_are_clipped():
    audio = prepare_audio(np.array([2.0, -2.0], dtype=np.float32))
    assert audio.max() == pytest.approx(1.0)
    assert audio.min() == pytest.approx(-1.0)


def test_empty_audio_stays_empty():
    assert prepare_audio(np.array([], dtype=np.float32)).size == 0


def test_three_dimensions_are_rejected():
    with pytest.raises(ValueError):
        prepare_audio(np.zeros((2, 2, 2), dtype=np.float32))


def test_silence_detection():
    assert is_silent(np.zeros(1600, dtype=np.float32))
    assert not is_silent(np.full(1600, 0.2, dtype=np.float32))
