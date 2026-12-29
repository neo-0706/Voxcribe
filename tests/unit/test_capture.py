import numpy as np
import pytest

from voxcribe.audio.capture import DeviceError, MicrophoneCapture, resolve_device
from voxcribe.config.settings import AudioSettings


class FakeStream:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


class CapturingFactory:
    """Stream factory that records the streams it creates."""

    def __init__(self, error=None):
        self.streams: list[FakeStream] = []
        self.error = error

    def __call__(self, **kwargs):
        if self.error is not None:
            raise self.error
        stream = FakeStream(**kwargs)
        self.streams.append(stream)
        return stream


def make_capture(consumer, **overrides):
    settings = AudioSettings(**{"sample_rate": 16_000, "chunk_seconds": 4, **overrides})
    factory = CapturingFactory()
    return MicrophoneCapture(settings, consumer, stream_factory=factory), factory


def test_start_opens_stream_with_configured_values():
    received = []
    capture, factory = make_capture(received.append)

    capture.start()

    stream = factory.streams[0]
    assert stream.started
    assert stream.kwargs["samplerate"] == 16_000
    assert stream.kwargs["channels"] == 1
    assert stream.kwargs["dtype"] == "float32"
    assert stream.kwargs["blocksize"] == 1_600
    assert capture.is_running

    stream.kwargs["callback"](np.ones((1600, 1), dtype=np.float32), 1600, None, None)
    assert len(received) == 1
    assert received[0].shape == (1600, 1)
    assert received[0].dtype == np.float32


def test_start_is_idempotent_and_stop_releases_resources():
    capture, factory = make_capture(lambda block: None)

    capture.start()
    capture.start()
    assert len(factory.streams) == 1

    capture.stop()
    assert factory.streams[0].stopped
    assert factory.streams[0].closed
    assert not capture.is_running

    capture.stop()


def test_device_failure_is_reported():
    factory = CapturingFactory(error=RuntimeError("PortAudioError: no default input device"))
    capture = MicrophoneCapture(AudioSettings(), lambda block: None, stream_factory=factory)

    with pytest.raises(DeviceError, match="cannot start microphone capture"):
        capture.start()
    assert not capture.is_running


def test_callback_failure_is_counted_and_stream_stays_open():
    def consumer(block):
        raise RuntimeError("downstream failure")

    capture, factory = make_capture(consumer)
    capture.start()
    factory.streams[0].kwargs["callback"](np.ones((1600, 1), dtype=np.float32), 1600, None, None)

    assert capture.callback_errors == 1
    assert capture.is_running


def test_context_manager_starts_and_stops():
    capture, factory = make_capture(lambda block: None)

    with capture:
        assert capture.is_running
    assert not capture.is_running
    assert factory.streams[0].closed


def test_resolve_device_accepts_indices():
    assert resolve_device(None) is None
    assert resolve_device(2) == 2
    assert resolve_device("3") == 3


def test_resolve_device_rejects_unknown_name():
    with pytest.raises(DeviceError):
        resolve_device("definitely-not-a-real-microphone")
