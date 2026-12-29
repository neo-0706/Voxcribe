import io
import json
import logging

from voxcribe.config.logging import configure_logging, default_log_file
from voxcribe.config.settings import LoggingSettings


def test_text_logging_writes_to_stream():
    stream = io.StringIO()
    configure_logging(LoggingSettings(level="INFO"), stream=stream)
    logging.getLogger("voxcribe.test").info("capture started")

    output = stream.getvalue()
    assert "capture started" in output
    assert "INFO" in output


def test_json_logging_is_structured():
    stream = io.StringIO()
    configure_logging(LoggingSettings(level="DEBUG", format="json"), stream=stream)
    logging.getLogger("voxcribe.test").warning("device busy")

    payload = json.loads(stream.getvalue().strip())
    assert payload["level"] == "WARNING"
    assert payload["logger"] == "voxcribe.test"
    assert payload["message"] == "device busy"
    assert "time" in payload


def test_configure_logging_replaces_handlers():
    stream = io.StringIO()
    configure_logging(LoggingSettings(), stream=stream)
    configure_logging(LoggingSettings(), stream=stream)
    assert len(logging.getLogger().handlers) == 1


def test_log_file_receives_records(tmp_path):
    log_file = tmp_path / "logs" / "voxcribe.log"
    stream = io.StringIO()

    configure_logging(LoggingSettings(level="INFO"), stream=stream, file=log_file)
    logging.getLogger("voxcribe.test").info("packaged start")

    assert "packaged start" in log_file.read_text(encoding="utf-8")
    assert len(logging.getLogger().handlers) == 2
    for handler in logging.getLogger().handlers:
        handler.close()
        logging.getLogger().removeHandler(handler)


def test_missing_stderr_still_writes_the_log_file(tmp_path, monkeypatch):
    import sys

    log_file = tmp_path / "voxcribe.log"
    monkeypatch.setattr(sys, "stderr", None)

    configure_logging(LoggingSettings(level="INFO"), file=log_file)
    logging.getLogger("voxcribe.test").info("no console here")

    assert len(logging.getLogger().handlers) == 1
    assert "no console here" in log_file.read_text(encoding="utf-8")
    for handler in logging.getLogger().handlers:
        handler.close()
        logging.getLogger().removeHandler(handler)


def test_default_log_file_lives_under_local_app_data(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    log_file = default_log_file()

    assert log_file == tmp_path / "Voxcribe" / "logs" / "voxcribe.log"
    assert log_file.parent.is_dir()
