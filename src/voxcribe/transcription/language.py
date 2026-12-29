"""Stabilized language reporting across successive audio chunks.

Whisper detects a language for each audio chunk. On short or noisy chunks the
detection can flip, for example from Persian to Arabic or to an unrelated
language. The tracker keeps the reported language steady:

- A configured language (``fa`` or ``en``) always wins.
- Only supported languages with enough audio and confidence can set or change
  the language.
- A change needs ``switch_confirmations`` consecutive reliable chunks that agree
  on the new language.

This is not word-level language detection. Mixed speech can still switch
between chunks after the confirmation window.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

DEFAULT_SUPPORTED_LANGUAGES: tuple[str, ...] = ("fa", "en")


class LanguageTracker:
    """Decide the reported language from per-chunk model detections."""

    def __init__(
        self,
        configured_language: str | None = None,
        *,
        min_probability: float = 0.6,
        min_chunk_seconds: float = 1.0,
        switch_confirmations: int = 2,
        supported_languages: tuple[str, ...] = DEFAULT_SUPPORTED_LANGUAGES,
    ) -> None:
        if switch_confirmations < 1:
            raise ValueError("switch_confirmations must be at least 1")
        self._configured = configured_language
        self._min_probability = min_probability
        self._min_chunk_seconds = min_chunk_seconds
        self._confirmations = switch_confirmations
        self._supported = supported_languages
        self._current: str | None = configured_language
        self._pending: str | None = None
        self._pending_count = 0
        self._switches = 0

    @property
    def configured(self) -> str | None:
        return self._configured

    @property
    def current(self) -> str:
        """Current reported language, or ``"unknown"`` before the first lock."""
        return self._current or "unknown"

    @property
    def switches(self) -> int:
        """Number of committed language changes in auto mode."""
        return self._switches

    def reset(self) -> None:
        self._current = self._configured
        self._pending = None
        self._pending_count = 0
        self._switches = 0

    def observe(
        self,
        detected_language: str,
        probability: float,
        duration_seconds: float,
    ) -> str:
        """Return the reported language after one chunk detection."""
        if self._configured is not None:
            return self._configured
        detected = (detected_language or "").strip().lower()
        if detected not in self._supported:
            logger.debug("ignoring unsupported language detection %r", detected)
            return self.current

        reliable = (
            probability >= self._min_probability and duration_seconds >= self._min_chunk_seconds
        )
        if self._current is None:
            if reliable:
                self._current = detected
            # Report the raw detection until a reliable chunk locks the language.
            return self._current or detected

        if detected == self._current:
            self._pending = None
            self._pending_count = 0
            return self._current

        if not reliable:
            logger.debug(
                "ignoring weak detection %s (p=%.2f, %.1fs)",
                detected,
                probability,
                duration_seconds,
            )
            return self._current

        if detected == self._pending:
            self._pending_count += 1
        else:
            self._pending = detected
            self._pending_count = 1

        if self._pending_count >= self._confirmations:
            logger.info("language switched %s -> %s", self._current, detected)
            self._current = detected
            self._pending = None
            self._pending_count = 0
            self._switches += 1
        return self._current
