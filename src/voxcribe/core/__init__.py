"""Core application layer: session, worker, events and audio file helpers."""

from voxcribe.core.audio_io import read_wav
from voxcribe.core.events import (
    EventBus,
    RecognitionError,
    RecognitionStarted,
    SessionError,
    SessionState,
    SessionStateChanged,
    TranscriptUpdate,
)
from voxcribe.core.harness import TranscriptionHarness
from voxcribe.core.session import SessionStateError, TranscriptionSession
from voxcribe.core.transcript import TranscriptManager, TranscriptSegment

__all__ = [
    "EventBus",
    "RecognitionError",
    "RecognitionStarted",
    "SessionError",
    "SessionState",
    "SessionStateChanged",
    "SessionStateError",
    "TranscriptManager",
    "TranscriptSegment",
    "TranscriptUpdate",
    "TranscriptionHarness",
    "TranscriptionSession",
    "read_wav",
]
