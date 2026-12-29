"""Logging setup.

Transcript content is never logged at INFO level. Messages carry module names,
durations and error types so that problems can be diagnosed without leaking
speech content.

A packaged desktop build has no console, because the windowed executable has no
standard error stream. In that case the window writes the same records to a log
file, using :func:`default_log_file`, so problems stay diagnosable.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from voxcribe.config.settings import LoggingSettings

_LOG_MAX_BYTES = 1_000_000
_LOG_BACKUPS = 3


class JsonFormatter(logging.Formatter):
    """Format one log record as a single JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def is_frozen() -> bool:
    """True when the code runs from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def default_log_file() -> Path:
    """Writable log path for the packaged window.

    ``%LOCALAPPDATA%\\Voxcribe\\logs\\voxcribe.log`` on Windows, a dot directory
    elsewhere. Falls back to the system temporary directory when the usual
    place is not writable.
    """
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) / "Voxcribe" if base else Path.home() / ".voxcribe"
    log_dir = root / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        probe = log_dir / ".write-test"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return log_dir / "voxcribe.log"
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "voxcribe-logs"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback / "voxcribe.log"


def configure_logging(
    settings: LoggingSettings,
    stream: Any | None = None,
    file: str | Path | None = None,
) -> None:
    """Configure the root logger once. Safe to call more than once.

    ``stream`` defaults to standard error; when it is missing (windowed build)
    no stream handler is added. A rotating file handler is added when ``file``
    is given, so a packaged window keeps its diagnostics.
    """
    if settings.format == "json":
        formatter: logging.Formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )

    handlers: list[logging.Handler] = []
    target_stream = stream if stream is not None else sys.stderr
    if target_stream is not None:
        stream_handler = logging.StreamHandler(target_stream)
        stream_handler.setFormatter(formatter)
        handlers.append(stream_handler)

    log_path_text = file if file is not None else settings.file
    if log_path_text:
        log_path = Path(log_path_text).expanduser()
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.handlers.RotatingFileHandler(
                log_path,
                maxBytes=_LOG_MAX_BYTES,
                backupCount=_LOG_BACKUPS,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            handlers.append(file_handler)
        except OSError:
            # A read-only folder must not stop the application.
            if target_stream is not None:
                logging.getLogger(__name__).warning("cannot write the log file %s", log_path)

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(settings.level)
