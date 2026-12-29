"""PySide6 desktop interface for Voxcribe."""

from __future__ import annotations

__all__ = ["GuiController", "MainWindow", "run_gui"]


def __getattr__(name: str):
    """Import Qt modules lazily so tests of the core do not need PySide6."""
    if name == "GuiController":
        from voxcribe.gui.controller import GuiController

        return GuiController
    if name == "MainWindow":
        from voxcribe.gui.main_window import MainWindow

        return MainWindow
    if name == "run_gui":
        from voxcribe.gui.app import run_gui

        return run_gui
    raise AttributeError(name)
