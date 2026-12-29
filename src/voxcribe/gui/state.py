"""Application states and user-facing labels for the desktop window."""

from __future__ import annotations

from enum import StrEnum


class AppState(StrEnum):
    """What the window is doing right now."""

    IDLE = "idle"
    INITIALIZING = "initializing"
    RECORDING = "recording"
    PROCESSING = "processing"
    STOPPING = "stopping"
    ERROR = "error"

    @property
    def is_active(self) -> bool:
        """True while a session may still hold the microphone or worker."""
        return self in (
            AppState.INITIALIZING,
            AppState.RECORDING,
            AppState.PROCESSING,
            AppState.STOPPING,
        )


STATE_LABELS: dict[AppState, str] = {
    AppState.IDLE: "Idle",
    AppState.INITIALIZING: "Starting",
    AppState.RECORDING: "Recording",
    AppState.PROCESSING: "Recording",
    AppState.STOPPING: "Stopping",
    AppState.ERROR: "Error",
}

LANGUAGE_LABELS: dict[str, str] = {
    "fa": "Persian",
    "en": "English",
    "unknown": "Detecting",
}


def language_label(code: str) -> str:
    """Human readable name for a language code, or the code itself."""
    return LANGUAGE_LABELS.get(code, code.upper() if code else "Detecting")
