"""Transcript display with per-chunk right-to-left and left-to-right blocks.

Whisper returns text per chunk. Each chunk is added as one paragraph. The
paragraph direction follows the stabilized language of that chunk, so Persian
chunks render right to left and English chunks render left to right even when
they follow each other. The Unicode bidirectional algorithm then places mixed
words inside a paragraph.

Limitation: direction is chosen per chunk, not per word. A chunk that switches
language mid-sentence is laid out by the bidi algorithm from the chunk's
direction, which is normally the best available choice for Whisper output.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QWidget

_PERSIAN_RANGES = (
    (0x0600, 0x06FF),  # Arabic, includes Persian
    (0x0750, 0x077F),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)


def text_is_rtl(text: str) -> bool | None:
    """Direction from the first strong letter, or None when there is none."""
    for char in text:
        if char.isalpha():
            code = ord(char)
            return any(start <= code <= end for start, end in _PERSIAN_RANGES)
    return None


def block_is_rtl(language: str, text: str) -> bool:
    """Decide the paragraph direction for one chunk.

    The chunk text wins over the detected language: language stabilization can
    briefly keep a previous language, but the script in the text is visible and
    must decide how the paragraph is drawn. The language is used only when the
    text has no letters, for example digits or punctuation alone.
    """
    from_text = text_is_rtl(text)
    if from_text is not None:
        return from_text
    return language == "fa"


class TranscriptView(QPlainTextEdit):
    """Read-only transcript area. Text stays selectable and copyable."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.setPlaceholderText(
            "Your transcript will appear here.\nPress Start Recording and begin to speak."
        )
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        font = QFont()
        font.setPointSize(12)
        self.setFont(font)
        self.setTabChangesFocus(True)

    def append_chunk(self, text: str, language: str = "") -> None:
        """Add one committed chunk as a new paragraph with the correct direction."""
        cleaned = " ".join(text.split())
        if not cleaned:
            return

        rtl = block_is_rtl(language, cleaned)
        block_format = QTextBlockFormat()
        block_format.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        )
        block_format.setAlignment(
            Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        )

        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if self.document().isEmpty():
            cursor.setBlockFormat(block_format)
        else:
            cursor.insertBlock(block_format)
        cursor.setCharFormat(QTextCharFormat())
        cursor.insertText(cleaned)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def transcript_text(self) -> str:
        """The visible transcript, without trailing blank lines."""
        return self.toPlainText().strip()

    def clear(self) -> None:
        self.document().clear()
