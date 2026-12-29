"""Read PCM WAV files into mono ``float32`` samples."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from voxcribe.audio.processing import prepare_audio

_SUPPORTED_WIDTHS = {1: np.uint8, 2: np.int16, 4: np.int32}


def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """Return ``(mono float32 samples, sample_rate)`` for a PCM WAV file."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"audio file not found: {file_path}")
    with wave.open(str(file_path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        sample_rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
    if width not in _SUPPORTED_WIDTHS:
        raise ValueError(f"unsupported WAV sample width: {width} bytes")

    dtype = _SUPPORTED_WIDTHS[width]
    audio = np.frombuffer(raw, dtype=dtype)
    if width == 1:
        # 8-bit WAV is unsigned; center it before scaling.
        audio = audio.astype(np.int16) - 128
    if channels > 1:
        audio = audio.reshape(-1, channels)
    return prepare_audio(audio), sample_rate
