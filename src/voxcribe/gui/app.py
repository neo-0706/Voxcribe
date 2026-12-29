"""Entry point for the Voxcribe desktop application.

Run it with ``voxcribe-gui``, ``voxcribe gui`` or ``python -m voxcribe.gui``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from voxcribe.config.logging import configure_logging, default_log_file, is_frozen
from voxcribe.config.settings import Settings, load_settings
from voxcribe.gui.controller import GuiController
from voxcribe.gui.main_window import MainWindow
from voxcribe.gui.style import STYLE_SHEET

logger = logging.getLogger(__name__)

_ICON_PATH = Path(__file__).resolve().parent / "assets" / "voxcribe.ico"


def create_application(argv: list[str] | None = None) -> QApplication:
    """Return the running ``QApplication`` or create one."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("Voxcribe")
    app.setOrganizationName("Voxcribe")
    if _ICON_PATH.is_file():
        app.setWindowIcon(QIcon(str(_ICON_PATH)))
    else:
        logger.debug("application icon not found at %s", _ICON_PATH)
    app.setStyleSheet(STYLE_SHEET)
    return app


def build_window(settings: Settings, controller: GuiController | None = None) -> MainWindow:
    """Create the main window with its controller. Recording does not start here."""
    controller = controller or GuiController(settings)
    return MainWindow(controller)


def run_gui(settings: Settings | None = None, argv: list[str] | None = None) -> int:
    """Start the desktop application and block until the window closes."""
    settings = settings or load_settings()
    log_file = settings.logging.file
    if log_file is None and is_frozen():
        # A windowed build has no console, so keep the log in a file.
        log_file = default_log_file()
    configure_logging(settings.logging, file=log_file)
    app = create_application(argv)
    window = build_window(settings)
    window.show()
    logger.info("Voxcribe window opened")
    return app.exec()


def main() -> None:
    """Console script entry point for ``voxcribe-gui``."""
    raise SystemExit(run_gui())
