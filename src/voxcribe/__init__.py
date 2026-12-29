"""Voxcribe: local live speech-to-text for Persian and English."""

from importlib.metadata import PackageNotFoundError, version

try:  # pragma: no cover - trivial import-time metadata lookup
    __version__ = version("voxcribe")
except PackageNotFoundError:  # pragma: no cover - source checkout without install
    __version__ = "0.1.0"

__all__ = ["__version__"]
