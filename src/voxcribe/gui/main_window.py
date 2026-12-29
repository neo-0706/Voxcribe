"""Main window: branding, recording controls, status, transcript and messages."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from voxcribe.gui.controller import GuiController
from voxcribe.gui.state import STATE_LABELS, AppState, language_label
from voxcribe.gui.transcript_view import TranscriptView

logger = logging.getLogger(__name__)

_DOT_COLORS = {
    "idle": "#94a3b8",
    "initializing": "#d97706",
    "recording": "#dc2626",
    "processing": "#2563eb",
    "stopping": "#d97706",
    "error": "#b42323",
}


class MainWindow(QMainWindow):
    """The only window of the application."""

    def __init__(self, controller: GuiController) -> None:
        super().__init__()
        self._controller = controller
        self.setWindowTitle("Voxcribe — Live Speech to Text")
        self.setMinimumSize(760, 520)
        self.resize(960, 660)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        layout.addWidget(self._build_header())
        layout.addWidget(self._build_controls())
        layout.addWidget(self._build_status_card())
        layout.addWidget(self._build_transcript_card(), stretch=1)
        self._message_label = QLabel("Press Start Recording to begin.")
        self._message_label.setObjectName("messageLabel")
        self._message_label.setProperty("severity", "info")
        self._message_label.setWordWrap(True)
        layout.addWidget(self._message_label)

        controller.state_changed.connect(self._on_state_changed)
        controller.transcript_added.connect(self._on_transcript_added)
        controller.language_changed.connect(self._on_language_changed)
        controller.processing_changed.connect(self._on_processing_changed)
        controller.message.connect(self._show_message)

        self._apply_state(controller.state)
        self._on_language_changed(controller.language)

    # -- construction ----------------------------------------------------------

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        layout = QVBoxLayout(header)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(2)

        name = QLabel("Voxcribe")
        name.setObjectName("appName")
        tagline = QLabel("Live speech to text · Persian and English · Runs on this computer")
        tagline.setObjectName("tagline")
        tagline.setWordWrap(True)
        layout.addWidget(name)
        layout.addWidget(tagline)
        return header

    def _build_controls(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.start_button = QPushButton("Start Recording")
        self.start_button.setObjectName("primaryButton")
        self.start_button.setToolTip("Start listening to the microphone (Ctrl+R)")
        self.start_button.setShortcut("Ctrl+R")
        self.start_button.clicked.connect(self._controller.start_recording)

        self.stop_button = QPushButton("Stop Recording")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setToolTip("Stop listening and finish the queued audio (Ctrl+.)")
        self.stop_button.setShortcut("Ctrl+.")
        self.stop_button.clicked.connect(self._controller.stop_recording)

        self.copy_button = QPushButton("Copy Transcript")
        self.copy_button.setToolTip("Copy the whole transcript to the clipboard (Ctrl+Shift+C)")
        self.copy_button.setShortcut("Ctrl+Shift+C")
        self.copy_button.clicked.connect(self.copy_transcript)

        self.clear_button = QPushButton("Clear Transcript")
        self.clear_button.setToolTip("Delete the transcript after a confirmation")
        self.clear_button.clicked.connect(self.clear_transcript)

        layout.addWidget(self.start_button)
        layout.addWidget(self.stop_button)
        layout.addStretch(1)
        layout.addWidget(self.copy_button)
        layout.addWidget(self.clear_button)
        return row

    def _build_status_card(self) -> QWidget:
        card = QWidget()
        card.setObjectName("statusCard")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(28)

        self._recording_dot, self._recording_value, recording_group = self._status_group(
            "Recording status"
        )
        self._processing_dot, self._processing_value, processing_group = self._status_group(
            "Audio processing"
        )
        self._language_dot, self._language_value, language_group = self._status_group(
            "Detected language"
        )

        layout.addWidget(recording_group)
        layout.addWidget(processing_group)
        layout.addWidget(language_group)
        layout.addStretch(1)
        return card

    def _status_group(self, caption: str) -> tuple[QLabel, QLabel, QWidget]:
        group = QWidget()
        layout = QHBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        dot = QLabel()
        dot.setFixedSize(10, 10)
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)
        title = QLabel(caption)
        title.setObjectName("statusCaption")
        value = QLabel("Idle")
        value.setObjectName("statusValue")
        text_layout.addWidget(title)
        text_layout.addWidget(value)

        layout.addWidget(dot, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(text_layout)
        return dot, value, group

    def _build_transcript_card(self) -> QWidget:
        card = QWidget()
        card.setObjectName("transcriptCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)

        title = QLabel("Transcript")
        title.setObjectName("statusCaption")
        self.transcript_view = TranscriptView()
        self.transcript_view.setAccessibleName("Transcript")
        layout.addWidget(title)
        layout.addWidget(self.transcript_view, stretch=1)
        return card

    # -- actions ---------------------------------------------------------------

    def copy_transcript(self) -> None:
        """Copy the whole transcript to the system clipboard."""
        text = self.transcript_view.transcript_text()
        if not text:
            self._show_message("There is no transcript to copy yet.", False)
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            self._show_message("The clipboard is not available.", True)
            return
        clipboard.setText(text)
        self._show_message(f"Copied {len(text)} characters to the clipboard.", False)

    def clear_transcript(self) -> None:
        """Ask first, then clear both the view and the session transcript."""
        if self._controller.state.is_active:
            self._show_message("Stop the recording before you clear the transcript.", True)
            return
        text = self.transcript_view.transcript_text()
        if not text:
            self._show_message("The transcript is already empty.", False)
            return
        if not self._confirm_clear():
            return
        self.transcript_view.clear()
        self._controller.clear_transcript()
        self._refresh_actions()

    def _confirm_clear(self) -> bool:
        """Ask with a light dialog that stays readable on every system theme."""
        box = QMessageBox(self)
        box.setWindowTitle("Clear transcript")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("Clear the whole transcript?")
        box.setInformativeText("This cannot be undone.")
        delete_button = box.addButton("Clear transcript", QMessageBox.ButtonRole.DestructiveRole)
        keep_button = box.addButton("Keep transcript", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep_button)
        box.setEscapeButton(keep_button)
        result = {"clear": False}
        delete_button.clicked.connect(lambda: result.update(clear=True))
        box.exec()
        return bool(result["clear"])

    # -- pipeline signals ------------------------------------------------------

    def _on_state_changed(self, value: str) -> None:
        self._apply_state(AppState(value))

    def _on_transcript_added(self, text: str, language: str) -> None:
        self.transcript_view.append_chunk(text, language)
        self._refresh_actions()

    def _on_language_changed(self, code: str) -> None:
        self._language_value.setText(language_label(code).capitalize())
        self._paint_dot(self._language_dot, "processing" if code != "unknown" else "idle")

    def _on_processing_changed(self, processing: bool) -> None:
        self._processing_value.setText("Processing audio" if processing else "Idle")
        self._paint_dot(self._processing_dot, "processing" if processing else "idle")

    def _apply_state(self, state: AppState) -> None:
        self._state = state
        self._recording_value.setText(STATE_LABELS[state])
        tone = "recording" if state is AppState.PROCESSING else state.value
        self._paint_dot(self._recording_dot, tone)
        if not state.is_active:
            self._on_processing_changed(False)
        self._refresh_actions()

    def _refresh_actions(self) -> None:
        state = self._controller.state
        has_text = bool(self.transcript_view.transcript_text())
        self.start_button.setEnabled(state in (AppState.IDLE, AppState.ERROR))
        self.stop_button.setEnabled(state.is_active and state is not AppState.STOPPING)
        self.copy_button.setEnabled(has_text)
        self.clear_button.setEnabled(has_text and not state.is_active)

    def _show_message(self, text: str, is_error: bool) -> None:
        self._message_label.setText(text)
        self._message_label.setProperty("severity", "error" if is_error else "info")
        style = self._message_label.style()
        if style is not None:
            style.unpolish(self._message_label)
            style.polish(self._message_label)

    @staticmethod
    def _paint_dot(dot: QLabel, tone: str) -> None:
        color = _DOT_COLORS.get(tone, _DOT_COLORS["idle"])
        dot.setStyleSheet(f"background: {color}; border-radius: 5px;")

    # -- shutdown --------------------------------------------------------------

    def closeEvent(self, event) -> None:
        """Stop recording and release the microphone before the window closes."""
        self._controller.shutdown()
        super().closeEvent(event)
