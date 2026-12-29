import wave

import numpy as np
import pytest

from voxcribe.core.audio_io import read_wav


def write_wav(path, samples, sample_rate=16_000, channels=1):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(np.asarray(samples, dtype=np.int16).tobytes())


def test_reads_mono_int16_wav(tmp_path):
    path = tmp_path / "mono.wav"
    write_wav(path, [0, 16384, -16384])

    audio, sample_rate = read_wav(path)

    assert sample_rate == 16_000
    assert audio.dtype == np.float32
    np.testing.assert_allclose(audio, [0.0, 0.5, -0.5], atol=1e-4)


def test_stereo_wav_is_mixed_to_mono(tmp_path):
    path = tmp_path / "stereo.wav"
    # Frames: (left, right)
    write_wav(path, [16384, -16384, 16384, 16384], channels=2)

    audio, _ = read_wav(path)

    assert audio.shape == (2,)
    np.testing.assert_allclose(audio, [0.0, 0.5], atol=1e-4)


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_wav(tmp_path / "missing.wav")
