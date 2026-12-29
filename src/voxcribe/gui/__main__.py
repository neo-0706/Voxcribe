"""Allow ``python -m voxcribe.gui``."""

from __future__ import annotations

import sys

from voxcribe.gui.app import run_gui

if __name__ == "__main__":
    sys.exit(run_gui())
