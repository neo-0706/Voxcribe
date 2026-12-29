"""Ordered transcript with simple chunk-boundary de-duplication.

When consecutive audio chunks overlap, Whisper can repeat the words at the
boundary. The manager removes the largest suffix/prefix word match between the
previous text and the new chunk. It does no other text correction.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Punctuation removed before words are compared. Persian marks are included.
_STRIP_CHARS = " \t\r\n.,;:!?\"'()[]{}<>…،؛؟«»-—–_/\\"


@dataclass(frozen=True)
class TranscriptSegment:
    """One committed piece of the transcript."""

    sequence: int | None
    text: str
    language: str = ""


def _normalize(word: str) -> str:
    return word.strip(_STRIP_CHARS).casefold()


class TranscriptManager:
    """Collect committed text in order and provide the full transcript.

    Thread-safe: the worker appends while the application layer reads.
    """

    def __init__(self, max_overlap_words: int = 8) -> None:
        if max_overlap_words < 0:
            raise ValueError("max_overlap_words must not be negative")
        self._max_overlap = max_overlap_words
        self._lock = threading.Lock()
        self._segments: list[TranscriptSegment] = []
        self._text = ""
        self._tail: list[str] = []
        self._last_sequence: int | None = None
        self._listeners: list[Callable[[str], None]] = []

    @property
    def text(self) -> str:
        """The complete transcript."""
        with self._lock:
            return self._text

    @property
    def segments(self) -> tuple[TranscriptSegment, ...]:
        with self._lock:
            return tuple(self._segments)

    @property
    def last_sequence(self) -> int | None:
        with self._lock:
            return self._last_sequence

    def subscribe(self, listener: Callable[[str], None]) -> Callable[[], None]:
        """Call ``listener(full_text)`` after every change. Returns unsubscribe."""
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def append(
        self,
        text: str,
        sequence: int | None = None,
        language: str = "",
    ) -> str:
        """Append text and return the part that was actually added.

        Out-of-order or repeated sequence numbers are ignored. A leading word
        overlap with the previous text is removed. Returns ``""`` when nothing
        was added.
        """
        cleaned = " ".join(text.split())
        if not cleaned:
            return ""

        with self._lock:
            if sequence is not None:
                if self._last_sequence is not None and sequence <= self._last_sequence:
                    logger.debug("ignoring out-of-order chunk sequence %s", sequence)
                    return ""
                self._last_sequence = sequence

            words = cleaned.split(" ")
            skip = self._overlap_length(words)
            if skip:
                logger.debug("removed %s boundary word(s) from chunk %s", skip, sequence)
            new_words = words[skip:]
            if not new_words:
                return ""

            appended = " ".join(new_words)
            self._segments.append(
                TranscriptSegment(sequence=sequence, text=appended, language=language)
            )
            self._text = f"{self._text} {appended}" if self._text else appended
            self._tail = (self._tail + new_words)[-self._max_overlap :] if self._max_overlap else []
            full_text = self._text
            listeners = list(self._listeners)

        for listener in listeners:
            try:
                listener(full_text)
            except Exception:
                logger.exception("transcript listener failed")
        return appended

    def clear(self) -> None:
        with self._lock:
            self._segments.clear()
            self._text = ""
            self._tail = []
            self._last_sequence = None

    def _overlap_length(self, new_words: list[str]) -> int:
        if not self._tail or self._max_overlap == 0:
            return 0
        limit = min(len(self._tail), len(new_words), self._max_overlap)
        for size in range(limit, 0, -1):
            previous = [_normalize(word) for word in self._tail[-size:]]
            candidate = [_normalize(word) for word in new_words[:size]]
            if previous == candidate:
                return size
        return 0
