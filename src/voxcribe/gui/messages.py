"""Turn technical errors into short messages a user can act on.

The full error and traceback stay in the log; the window only shows one of
these texts.
"""

from __future__ import annotations

from voxcribe.audio.capture import DeviceError
from voxcribe.core.session import SessionStateError
from voxcribe.transcription.engine import ModelLoadError, TranscriptionError

GENERIC_START_ERROR = (
    "Recording could not start. Check the microphone and the model settings, then try again."
)
GENERIC_ERROR = "Something went wrong. The details are in the log file."
MODEL_ERROR = (
    "The speech model could not be loaded. Check your internet connection and "
    "the model name, then try again."
)
MICROPHONE_ERROR = (
    "The microphone could not be used. Check that it is connected and not used "
    "by another application, then try again."
)
BUSY_ERROR = "A recording is already running. Stop it before you start another one."


def describe_error(exc: BaseException) -> str:
    """Friendly text for an exception raised while starting a session."""
    if isinstance(exc, DeviceError):
        return MICROPHONE_ERROR
    if isinstance(exc, ModelLoadError):
        return MODEL_ERROR
    if isinstance(exc, SessionStateError):
        return BUSY_ERROR
    if isinstance(exc, TranscriptionError):
        return GENERIC_START_ERROR
    return GENERIC_START_ERROR


def describe_event_error(error_type: str, message: str) -> str:
    """Friendly text for a ``SessionError`` event from the pipeline."""
    if error_type == "ModelLoadError":
        return MODEL_ERROR
    if error_type == "DeviceError":
        return MICROPHONE_ERROR
    if "microphone" in message.lower() or "device" in message.lower():
        return MICROPHONE_ERROR
    return GENERIC_ERROR
