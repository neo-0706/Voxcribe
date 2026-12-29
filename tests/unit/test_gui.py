"""GUI tests with a fake microphone and a fake recognition engine."""

from __future__ import annotations

import threading

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from voxcribe.audio.capture import DeviceError
from voxcribe.config.settings import AudioSettings, Settings
from voxcribe.core.events import (
    RecognitionError,
    SessionState,
    SessionStateChanged,
    TranscriptUpdate,
)
from voxcribe.gui.controller import GuiController
from voxcribe.gui.main_window import MainWindow
from voxcribe.gui.messages import describe_error, describe_event_error
from voxcribe.gui.state import AppState
from voxcribe.transcription.engine import (
    ModelLoadError,
    TranscriptionResult,
)


def test_gui_command_accepts_the_common_options():
    from voxcribe.cli import _build_parser

    args = _build_parser().parse_args(["gui", "--model", "tiny", "--language", "fa"])
    assert args.command == "gui"
    assert args.model == "tiny"
    assert args.language == "fa"


def test_create_application_reuses_the_instance(qtbot):
    from voxcribe.gui.app import create_application

    app = create_application([])
    assert create_application([]) is app


SAMPLE_RATE = 8000


class FakeEngine:
    def __init__(self, results=None, load_error=None, error_after=None, gate=None):
        self._results = list(results or [])
        self._load_error = load_error
        self._error_after = error_after
        self._gate = gate
        self.load_calls = 0
        self.calls = 0
        self.languages: list[str | None] = []

    def load(self):
        self.load_calls += 1
        if self._load_error is not None:
            raise self._load_error

    def transcribe(self, audio, sample_rate, language=None, prompt=None):
        self.languages.append(language)
        if self._gate is not None:
            self._gate.entered.set()
            self._gate.release.wait(5)
        index = self.calls
        self.calls += 1
        if self._error_after is not None and index >= self._error_after:
            raise RuntimeError("recognition exploded")
        if index < len(self._results):
            return self._results[index]
        return TranscriptionResult(text=f"chunk {index}", language="en", language_probability=0.9)


class Gate:
    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()


class FakeCapture:
    def __init__(self, settings, on_audio, chunks=1, start_error=None):
        self.settings = settings
        self.on_audio = on_audio
        self.chunks = chunks
        self.start_error = start_error
        self.started = False
        self.stopped = False

    def start(self):
        if self.start_error is not None:
            raise self.start_error
        self.started = True
        for _ in range(self.chunks):
            self.on_audio(np.full(SAMPLE_RATE, 0.1, dtype=np.float32))

    def stop(self):
        self.stopped = True


def make_settings():
    return Settings(
        audio=AudioSettings(sample_rate=SAMPLE_RATE, chunk_seconds=1.0),
        transcription={"model_size": "tiny"},
    )


class Harness:
    """Controller, window and the fake pieces a test inspects."""

    def __init__(self, qtbot, engine=None, chunks=1, start_error=None):
        self.captures: list[FakeCapture] = []

        def factory(audio_settings, on_audio):
            capture = FakeCapture(audio_settings, on_audio, chunks=chunks, start_error=start_error)
            self.captures.append(capture)
            return capture

        self.engine = engine or FakeEngine()
        self.controller = GuiController(make_settings(), self.engine, capture_factory=factory)
        self.window = MainWindow(self.controller)
        qtbot.addWidget(self.window)

    def wait_state(self, qtbot, state, timeout=5000):
        qtbot.waitUntil(lambda: self.controller.state is state, timeout=timeout)

    def wait_text(self, qtbot, text, timeout=5000):
        qtbot.waitUntil(
            lambda: self.window.transcript_view.transcript_text() == text, timeout=timeout
        )


def test_window_opens_idle(qtbot):
    harness = Harness(qtbot)
    window = harness.window

    assert "Voxcribe" in window.windowTitle()
    assert window.start_button.isEnabled()
    assert not window.stop_button.isEnabled()
    assert not window.copy_button.isEnabled()
    assert not window.clear_button.isEnabled()
    assert window.transcript_view.transcript_text() == ""
    assert harness.controller.state is AppState.IDLE


def test_start_and_stop_appends_transcript_and_keeps_it(qtbot):
    harness = Harness(qtbot, chunks=2)
    harness.window.start_button.click()

    qtbot.waitUntil(lambda: harness.controller.state.is_active, timeout=5000)
    harness.wait_text(qtbot, "chunk 0\nchunk 1")
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)

    assert harness.captures[0].started and harness.captures[0].stopped
    assert harness.window.start_button.isEnabled()
    assert not harness.window.stop_button.isEnabled()
    assert harness.window.copy_button.isEnabled()
    assert harness.window.transcript_view.transcript_text() == "chunk 0\nchunk 1"


def test_processing_indicator_follows_the_worker(qtbot):
    gate = Gate()
    harness = Harness(qtbot, engine=FakeEngine(gate=gate))
    harness.window.start_button.click()

    assert gate.entered.wait(5)
    harness.wait_state(qtbot, AppState.PROCESSING)
    assert harness.window.stop_button.isEnabled()

    gate.release.set()
    harness.wait_state(qtbot, AppState.RECORDING)
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)


def test_persian_chunk_renders_right_to_left_after_english(qtbot):
    results = [
        TranscriptionResult(text="hello world", language="en", language_probability=0.99),
        TranscriptionResult(text="سلام دنیا", language="fa", language_probability=0.99),
    ]
    harness = Harness(qtbot, engine=FakeEngine(results=results), chunks=2)
    harness.window.start_button.click()
    harness.wait_text(qtbot, "hello world\nسلام دنیا")
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)

    document = harness.window.transcript_view.document()
    first = document.findBlockByNumber(0)
    second = document.findBlockByNumber(1)
    assert first.blockFormat().layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert second.blockFormat().layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert "Persian" in harness.window._language_value.text() or "English" in (
        harness.window._language_value.text()
    )


def test_copy_transcript_uses_the_clipboard(qtbot):
    harness = Harness(qtbot, chunks=2)
    harness.window.start_button.click()
    harness.wait_text(qtbot, "chunk 0\nchunk 1")
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)

    harness.window.copy_button.click()
    assert QGuiApplication.clipboard().text() == "chunk 0\nchunk 1"


def test_copy_with_empty_transcript_reports_it(qtbot):
    harness = Harness(qtbot)
    assert not harness.window.copy_button.isEnabled()
    harness.window.copy_transcript()
    assert "no transcript" in harness.window._message_label.text().lower()


def test_clear_asks_for_confirmation_and_syncs_the_session(qtbot, monkeypatch):
    harness = Harness(qtbot, chunks=1)
    harness.window.start_button.click()
    harness.wait_text(qtbot, "chunk 0")
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)

    monkeypatch.setattr(harness.window, "_confirm_clear", lambda: False)
    harness.window.clear_button.click()
    assert harness.window.transcript_view.transcript_text() == "chunk 0"

    monkeypatch.setattr(harness.window, "_confirm_clear", lambda: True)
    harness.window.clear_button.click()
    assert harness.window.transcript_view.transcript_text() == ""
    assert not harness.window.copy_button.isEnabled()
    assert harness.controller.session is not None
    assert harness.controller.session.transcript.text == ""


def test_clear_is_disabled_while_recording(qtbot):
    gate = Gate()
    harness = Harness(qtbot, engine=FakeEngine(gate=gate))
    harness.window.start_button.click()
    assert gate.entered.wait(5)
    qtbot.waitUntil(lambda: harness.controller.state.is_active, timeout=5000)
    assert not harness.window.clear_button.isEnabled()

    harness.window.clear_transcript()
    assert "stop the recording" in harness.window._message_label.text().lower()
    gate.release.set()
    harness.window.close()


def test_rapid_start_clicks_open_one_session(qtbot):
    gate = Gate()
    harness = Harness(qtbot, engine=FakeEngine(gate=gate))
    harness.window.start_button.click()
    harness.window.start_button.click()

    qtbot.waitUntil(lambda: len(harness.captures) == 1, timeout=5000)
    assert len(harness.captures) == 1
    assert gate.entered.wait(5)
    gate.release.set()
    harness.window.close()


def test_microphone_failure_shows_a_friendly_error(qtbot):
    harness = Harness(qtbot, start_error=DeviceError("no microphone"))
    harness.window.start_button.click()
    harness.wait_state(qtbot, AppState.ERROR)

    message = harness.window._message_label.text().lower()
    assert "microphone" in message
    assert "traceback" not in message
    assert harness.window.start_button.isEnabled()
    assert not harness.window.stop_button.isEnabled()
    assert harness.window._recording_value.text() == "Error"


def test_model_load_failure_shows_a_friendly_error(qtbot):
    harness = Harness(qtbot, engine=FakeEngine(load_error=ModelLoadError("bad model")))
    harness.window.start_button.click()
    harness.wait_state(qtbot, AppState.ERROR)

    assert "model" in harness.window._message_label.text().lower()
    assert harness.captures[0].stopped
    assert harness.window.start_button.isEnabled()


def test_settings_combos_show_the_current_configuration(qtbot):
    harness = Harness(qtbot)

    assert harness.window.model_combo.currentText() == "tiny"
    assert harness.window.language_combo.currentData() == "auto"
    assert harness.window.model_combo.isEnabled()


def test_language_choice_applies_to_the_next_recording(qtbot):
    harness = Harness(qtbot)
    combo = harness.window.language_combo
    combo.setCurrentIndex(combo.findData("fa"))
    assert harness.controller.settings.transcription.language == "fa"

    harness.window.start_button.click()
    harness.wait_text(qtbot, "chunk 0")
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)

    assert harness.engine.languages == ["fa"]


def test_settings_controls_are_disabled_while_recording(qtbot):
    gate = Gate()
    harness = Harness(qtbot, engine=FakeEngine(gate=gate))
    harness.window.start_button.click()
    assert gate.entered.wait(5)
    qtbot.waitUntil(lambda: harness.controller.state.is_active, timeout=5000)

    assert not harness.window.model_combo.isEnabled()
    assert not harness.window.language_combo.isEnabled()

    gate.release.set()
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)
    assert harness.window.model_combo.isEnabled()


def test_model_change_replaces_only_an_owned_engine(qtbot):
    controller = GuiController(make_settings())
    window = MainWindow(controller)
    qtbot.addWidget(window)
    before = controller.engine

    window.model_combo.setCurrentText("base")

    assert controller.settings.transcription.model_size == "base"
    assert controller.engine is not before
    assert controller.engine.model_size == "base"


def test_injected_engine_is_kept_after_a_model_change(qtbot):
    harness = Harness(qtbot)
    engine = harness.controller.engine

    harness.window.model_combo.setCurrentText("base")

    assert harness.controller.engine is engine
    assert harness.controller.settings.transcription.model_size == "base"


def test_invalid_language_setting_is_rejected():
    controller = GuiController(make_settings())

    with pytest.raises(ValueError):
        controller.apply_recognition_settings(language="de")


def test_delay_status_shows_backlog_and_resets(qtbot):
    gate = Gate()
    harness = Harness(qtbot, engine=FakeEngine(gate=gate))
    harness.window.start_button.click()
    assert gate.entered.wait(5)
    qtbot.waitUntil(lambda: harness.controller.state.is_active, timeout=5000)

    harness.controller._handle_event(
        TranscriptUpdate(
            session_id=1,
            sequence=0,
            text="hello",
            transcript="hello",
            language="en",
            backlog_seconds=2.0,
            queue_depth=1,
        )
    )
    assert "2.0 s behind" in harness.window._delay_value.text()

    gate.release.set()
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)
    assert harness.window._delay_value.text() == "Idle"


def test_recognition_error_keeps_recording(qtbot):
    harness = Harness(qtbot, engine=FakeEngine(error_after=1), chunks=2)
    harness.window.start_button.click()
    harness.wait_text(qtbot, "chunk 0")
    qtbot.waitUntil(
        lambda: "could not be recognized" in harness.window._message_label.text().lower(),
        timeout=5000,
    )
    assert harness.controller.state.is_active
    harness.window.stop_button.click()
    harness.wait_state(qtbot, AppState.IDLE)


def test_stop_warns_when_queued_audio_was_abandoned(qtbot):
    class StubSession:
        incomplete_audio = True
        state = SessionState.STOPPED

        def stop(self, *args, **kwargs):
            return None

    harness = Harness(qtbot)
    harness.controller._session = StubSession()

    harness.controller._handle_event(SessionStateChanged(1, SessionState.STOPPED))

    message = harness.window._message_label.text().lower()
    assert "not transcribed" in message
    assert "smaller model" in message


def test_late_recording_message_does_not_hide_a_recognition_error(qtbot):
    harness = Harness(qtbot)
    harness.controller._handle_event(RecognitionError(1, 0, "RuntimeError", "boom"))
    harness.controller._handle_event(SessionStateChanged(1, SessionState.RUNNING))

    assert "could not be recognized" in harness.window._message_label.text().lower()


def test_close_stops_recording_and_releases_capture(qtbot):
    gate = Gate()
    harness = Harness(qtbot, engine=FakeEngine(gate=gate))
    harness.window.start_button.click()
    assert gate.entered.wait(5)
    session = harness.controller.session
    assert session is not None

    harness.window.close()
    gate.release.set()

    assert harness.captures[0].stopped
    assert session.state in (SessionState.STOPPED, SessionState.FAILED)
    qtbot.waitUntil(lambda: session.state is SessionState.STOPPED, timeout=5000)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (DeviceError("x"), "microphone"),
        (ModelLoadError("x"), "model"),
        (RuntimeError("x"), "could not start"),
    ],
)
def test_describe_error(error, expected):
    assert expected in describe_error(error).lower()


def test_describe_event_error_uses_friendly_text():
    assert "model" in describe_event_error("ModelLoadError", "bad").lower()
    assert "microphone" in describe_event_error("DeviceError", "bad").lower()
    assert "log" in describe_event_error("Other", "unexpected").lower()
