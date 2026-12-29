"""Microphone capture on top of sounddevice.

The capture object only forwards raw blocks to a callback. Speech recognition
must never run inside the sounddevice callback: the callback pushes samples into
:class:`voxcribe.audio.buffer.AudioChunker`, and a worker thread does the slow
work later.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from voxcribe.config.settings import AudioSettings

logger = logging.getLogger(__name__)

AudioCallback = Callable[[np.ndarray], None]


class AudioError(RuntimeError):
    """Base error for audio capture problems."""


class DeviceError(AudioError):
    """The requested or default input device cannot be used."""


@dataclass(frozen=True)
class InputDevice:
    """Description of an available input device."""

    index: int
    name: str
    max_input_channels: int
    default_sample_rate: float


class InputStreamLike(Protocol):
    """Minimal subset of ``sounddevice.InputStream`` that we rely on."""

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


StreamFactory = Callable[..., InputStreamLike]


def _default_stream_factory(**kwargs: Any) -> InputStreamLike:
    try:
        import sounddevice as sd
    except OSError as exc:  # PortAudio library missing
        raise DeviceError(f"sounddevice/PortAudio is not available: {exc}") from exc
    return sd.InputStream(**kwargs)


def list_input_devices() -> list[InputDevice]:
    """Return the available input devices. Raises :class:`DeviceError` on failure."""
    try:
        import sounddevice as sd

        default_index = sd.default.device[0]
        raw_devices = sd.query_devices()
    except Exception as exc:
        raise DeviceError(f"cannot query audio devices: {exc}") from exc

    devices: list[InputDevice] = []
    for index, raw in enumerate(raw_devices):
        channels = int(raw.get("max_input_channels", 0))
        if channels <= 0:
            continue
        name = str(raw.get("name", f"device {index}"))
        if index == default_index:
            name = f"{name} (default)"
        devices.append(
            InputDevice(
                index=index,
                name=name,
                max_input_channels=channels,
                default_sample_rate=float(raw.get("default_samplerate", 0.0)),
            )
        )
    return devices


def resolve_device(device: str | int | None) -> int | None:
    """Turn a device name or numeric string into an index for sounddevice."""
    if device is None or isinstance(device, int):
        return device
    text = device.strip()
    if text.isdigit():
        return int(text)
    try:
        import sounddevice as sd

        for index, raw in enumerate(sd.query_devices()):
            if str(raw.get("name", "")) == text:
                return index
    except Exception as exc:
        raise DeviceError(f"cannot query audio devices: {exc}") from exc
    raise DeviceError(f"no input device matches name {text!r}")


class MicrophoneCapture:
    """Capture microphone audio and forward raw blocks to ``on_audio``.

    The audio callback stays cheap: it copies the block and calls ``on_audio``.
    Errors raised by ``on_audio`` are logged and do not kill the stream.
    """

    def __init__(
        self,
        settings: AudioSettings,
        on_audio: AudioCallback,
        stream_factory: StreamFactory | None = None,
    ) -> None:
        self._settings = settings
        self._on_audio = on_audio
        self._stream_factory = stream_factory or _default_stream_factory
        self._stream: InputStreamLike | None = None
        self._lock = threading.Lock()
        self._callback_errors = 0

    @property
    def is_running(self) -> bool:
        return self._stream is not None

    @property
    def callback_errors(self) -> int:
        """Number of callback failures. Useful for diagnostics."""
        return self._callback_errors

    def start(self) -> None:
        """Open and start the input stream. Raises :class:`DeviceError` on failure."""
        with self._lock:
            if self._stream is not None:
                return
            try:
                device = resolve_device(self._settings.device)
                stream = self._stream_factory(
                    samplerate=self._settings.sample_rate,
                    blocksize=self._settings.block_size,
                    channels=self._settings.channels,
                    dtype="float32",
                    device=device,
                    callback=self._audio_callback,
                )
                stream.start()
            except DeviceError:
                raise
            except Exception as exc:
                raise DeviceError(f"cannot start microphone capture: {exc}") from exc
            self._stream = stream
            logger.info(
                "microphone capture started (sample_rate=%s, channels=%s, block=%s)",
                self._settings.sample_rate,
                self._settings.channels,
                self._settings.block_size,
            )

    def stop(self) -> None:
        """Stop capture and release the device. Safe to call twice."""
        with self._lock:
            stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            stream.stop()
        except Exception as exc:
            logger.warning("error while stopping audio stream: %s", exc)
        finally:
            try:
                stream.close()
            except Exception as exc:
                logger.warning("error while closing audio stream: %s", exc)
            logger.info("microphone capture stopped")

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        if status:
            logger.debug("audio callback status: %s", status)
        block = np.array(indata, dtype=np.float32, copy=True)
        try:
            self._on_audio(block)
        except Exception:
            self._callback_errors += 1
            logger.exception("audio callback failed; block dropped")

    def __enter__(self) -> MicrophoneCapture:
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.stop()
