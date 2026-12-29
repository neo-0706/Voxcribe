"""Audio preparation helpers shared by capture, buffering and recognition."""

from __future__ import annotations

import numpy as np

SILENCE_RMS_THRESHOLD = 1e-4


def prepare_audio(samples: np.ndarray | list[float]) -> np.ndarray:
    """Return mono, contiguous ``float32`` audio scaled to [-1.0, 1.0].

    Integer input is scaled from its full range. Multi-channel input (channels
    last) is averaged into mono.
    """
    audio = np.asarray(samples)
    if audio.size == 0:
        return np.empty(0, dtype=np.float32)
    if audio.ndim > 2:
        raise ValueError(f"expected 1-D or 2-D audio, got {audio.ndim} dimensions")

    if np.issubdtype(audio.dtype, np.integer):
        info = np.iinfo(audio.dtype)
        scale = float(max(abs(info.min), info.max))
        audio = audio.astype(np.float32) / scale
    else:
        audio = audio.astype(np.float32)

    if audio.ndim == 2:
        audio = audio.mean(axis=1)

    return np.ascontiguousarray(np.clip(audio, -1.0, 1.0), dtype=np.float32)


def is_silent(samples: np.ndarray, threshold: float = SILENCE_RMS_THRESHOLD) -> bool:
    """True when the audio is too quiet to contain useful speech."""
    audio = prepare_audio(samples)
    if audio.size == 0:
        return True
    rms = float(np.sqrt(np.mean(np.square(audio))))
    return rms < threshold
