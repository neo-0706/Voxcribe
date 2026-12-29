import io
import json
import logging

from voxcribe.config.logging import configure_logging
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
