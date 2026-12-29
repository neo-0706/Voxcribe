"""Stabilized language reporting across successive audio chunks.

Whisper detects a language for each audio chunk. On short or noisy chunks the
detection can flip, for example Persian being reported as Arabic, Vietnamese or
Japanese. The tracker keeps the reported language steady and adds cheap script
evidence from the recognized text:

- A configured language (``fa`` or ``en``) always wins.
- Only supported languages can set or change the language.
- When the audio detection is unsupported or unreliable, the script of the text
  is used instead. Persian and English use different scripts, so the text is
  strong evidence even when the audio detection is not.
- A chunk needs enough audio (and, for audio detection, enough confidence) to
  set or change the language.
- A change needs ``switch_confirmations`` consecutive reliable chunks that agree
  on the new language.

This is not word-level language detection. Mixed speech can still switch
between chunks after the confirmation window, and the reported language is the
dominant language of a chunk, not of every word in it.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

DEFAULT_SUPPORTED_LANGUAGES: tuple[str, ...] = ("fa", "en")

SCRIPT_LATIN = "latin"
SCRIPT_ARABIC = "arabic"

# Script -> language for the script evidence fallback. Extend this table together
# with ``supported_languages`` when another language is added.
SCRIPT_LANGUAGES: dict[str, str] = {
    SCRIPT_LATIN: "en",
    SCRIPT_ARABIC: "fa",
}

_ARABIC_RANGES = (
    (0x0600, 0x06FF),  # Arabic block, includes Persian letters
    (0x0750, 0x077F),  # Arabic Supplement
    (0x08A0, 0x08FF),  # Arabic Extended-A
    (0xFB50, 0xFDFF),  # Arabic Presentation Forms-A
    (0xFE70, 0xFEFF),  # Arabic Presentation Forms-B
)


def _is_arabic_letter(char: str) -> bool:
    code = ord(char)
    return any(start <= code <= end for start, end in _ARABIC_RANGES)


def script_evidence(text: str, min_letters: int = 3) -> tuple[str, float] | None:
    """Return ``(language, share)`` from the script of ``text``, or ``None``.

    ``share`` is the part of the letters that use the dominant script, between
    0.0 and 1.0. Digits, punctuation and spaces are ignored. A text with fewer
    than ``min_letters`` letters gives no evidence.
    """
    latin = 0
    arabic = 0
    for char in text:
        if not char.isalpha():
            continue
        if _is_arabic_letter(char):
            arabic += 1
        else:
            latin += 1
    total = latin + arabic
    if total < min_letters:
        return None
    if arabic >= latin:
        return SCRIPT_LANGUAGES[SCRIPT_ARABIC], arabic / total
    return SCRIPT_LANGUAGES[SCRIPT_LATIN], latin / total


def text_language_hint(text: str, min_letters: int = 3, min_share: float = 0.6) -> str | None:
    """Language suggested by the script of ``text``, or ``None`` when unclear."""
    evidence = script_evidence(text, min_letters=min_letters)
    if evidence is None:
        return None
    language, share = evidence
    return language if share >= min_share else None


class LanguageTracker:
    """Decide the reported language from per-chunk model detections and text."""

    def __init__(
        self,
        configured_language: str | None = None,
        *,
        min_probability: float = 0.6,
        min_chunk_seconds: float = 1.0,
        switch_confirmations: int = 2,
        supported_languages: tuple[str, ...] = DEFAULT_SUPPORTED_LANGUAGES,
        min_script_letters: int = 3,
        min_script_share: float = 0.6,
    ) -> None:
        if switch_confirmations < 1:
            raise ValueError("switch_confirmations must be at least 1")
        self._configured = configured_language
        self._min_probability = min_probability
        self._min_chunk_seconds = min_chunk_seconds
        self._confirmations = switch_confirmations
        self._supported = supported_languages
        self._min_script_letters = min_script_letters
        self._min_script_share = min_script_share
        self._current: str | None = configured_language
        self._confidence = 1.0 if configured_language is not None else 0.0
        self._pending: str | None = None
        self._pending_count = 0
        self._switches = 0
        self._script_fallbacks = 0

    @property
    def configured(self) -> str | None:
        return self._configured

    @property
    def current(self) -> str:
        """Current reported language, or ``"unknown"`` before the first lock."""
        return self._current or "unknown"

    @property
    def confidence(self) -> float:
        """Confidence of the reported language, from audio or script evidence."""
        return self._confidence if self._current is not None else 0.0

    @property
    def is_certain(self) -> bool:
        """True once a language is locked."""
        return self._current is not None

    @property
    def switches(self) -> int:
        """Number of committed language changes in auto mode."""
        return self._switches

    @property
    def script_fallbacks(self) -> int:
        """Chunks where the script of the text decided the language."""
        return self._script_fallbacks

    def reset(self) -> None:
        self._current = self._configured
        self._confidence = 1.0 if self._configured is not None else 0.0
        self._pending = None
        self._pending_count = 0
        self._switches = 0
        self._script_fallbacks = 0

    def observe(
        self,
        detected_language: str,
        probability: float,
        duration_seconds: float,
        text: str = "",
    ) -> str:
        """Return the reported language after one chunk.

        ``detected_language`` and ``probability`` come from the model. ``text``
        is the recognized text of the same chunk and is used only when the audio
        detection is unsupported or unreliable.
        """
        if self._configured is not None:
            return self._configured

        detected = (detected_language or "").strip().lower()
        evidence = script_evidence(text, min_letters=self._min_script_letters)
        hint = None
        share = 0.0
        if evidence is not None:
            hint, share = evidence
            if share < self._min_script_share:
                hint = None

        long_enough = duration_seconds >= self._min_chunk_seconds
        if detected in self._supported:
            candidate = detected
            reliable = long_enough and probability >= self._min_probability
        else:
            candidate = hint
            reliable = long_enough and hint is not None
            if hint is not None:
                self._script_fallbacks += 1
                logger.debug(
                    "using script evidence %s for unsupported detection %r",
                    hint,
                    detected,
                )
            else:
                logger.debug("ignoring unsupported language detection %r", detected)
                return self.current

        if candidate is None:
            return self.current

        confidence = probability if detected in self._supported else share

        if self._current is None:
            if reliable:
                self._current = candidate
                self._confidence = confidence
            # Report "unknown" until a reliable chunk locks the language.
            return self.current

        if candidate == self._current:
            self._pending = None
            self._pending_count = 0
            if reliable:
                self._confidence = confidence
            return self._current

        if not reliable:
            logger.debug(
                "ignoring weak detection %s (p=%.2f, share=%.2f, %.1fs)",
                candidate,
                probability,
                share,
                duration_seconds,
            )
            return self._current

        if candidate == self._pending:
            self._pending_count += 1
        else:
            self._pending = candidate
            self._pending_count = 1

        if self._pending_count >= self._confirmations:
            logger.info("language switched %s -> %s", self._current, candidate)
            self._current = candidate
            self._confidence = confidence
            self._pending = None
            self._pending_count = 0
            self._switches += 1
        return self._current
