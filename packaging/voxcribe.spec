# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Voxcribe Windows desktop build.

Build with the project virtual environment::

    .venv\\Scripts\\python.exe -m PyInstaller --noconfirm packaging\\voxcribe.spec

The result is a one-folder distribution in ``dist/Voxcribe``. One-folder is
chosen over one-file because Faster-Whisper, CTranslate2, ONNX Runtime and Qt
load shared libraries and plugins from disk; unpacking them for every start is
slower and makes model loading less reliable.

Model weights are not included. They download on the first recording and stay
in the Hugging Face cache, so the folder stays small and offline use works after
the first download.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent
ASSETS = ROOT / "src" / "voxcribe" / "gui" / "assets"

datas = [(str(ASSETS / "voxcribe.ico"), "voxcribe/gui/assets")]
binaries = []
hiddenimports = []

# No PyInstaller hook ships for these packages, so collect their data and native
# libraries explicitly. CTranslate2 needs its DLLs, ONNX Runtime runs the VAD
# filter, and tokenizers has a compiled extension.
for package in ("faster_whisper", "ctranslate2", "tokenizers", "onnxruntime"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

# sounddevice and av have hooks in pyinstaller-hooks-contrib; list them so a
# missing hook fails the build instead of breaking the packaged application.
hiddenimports += ["sounddevice", "av"]

EXCLUDES = [
        "tkinter",
        "pytest",
        "_pytest",
        "ruff",
        "matplotlib",
        "pandas",
        "scipy",
        "IPython",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuick3D",
        "PySide6.QtQuickWidgets",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtDesigner",
        "PySide6.QtUiTools",
        "PySide6.QtTest",
        "PySide6.QtBluetooth",
        "PySide6.QtPositioning",
        "PySide6.QtSql",
        "PySide6.QtSerialPort",
        "PySide6.QtNetworkAuth",
        "PySide6.QtWebSockets",
        "PySide6.QtWebChannel",
        "PySide6.QtNfc",
    "PySide6.QtSensors",
    "PySide6.QtSpatialAudio",
]


def analyse(script: str) -> Analysis:
    """One analysis per entry point, with the same collected runtime."""
    return Analysis(
        [str(ROOT / "src" / "voxcribe" / script)],
        pathex=[str(ROOT / "src")],
        binaries=binaries,
        datas=datas,
        hiddenimports=hiddenimports,
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        excludes=EXCLUDES,
        noarchive=False,
        optimize=0,
    )


gui_analysis = analyse("gui/__main__.py")
cli_analysis = analyse("__main__.py")

pyz = PYZ(gui_analysis.pure)
cli_pyz = PYZ(cli_analysis.pure)

exe = EXE(
    pyz,
    gui_analysis.scripts,
    [],
    exclude_binaries=True,
    name="Voxcribe",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS / "voxcribe.ico"),
)

# A console executable shares the same runtime folder. It is the packaged form of
# the ``voxcribe`` command and it makes file transcription and model checks
# possible on a machine without the development environment.
cli_exe = EXE(
    cli_pyz,
    cli_analysis.scripts,
    [],
    exclude_binaries=True,
    name="voxcribe-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS / "voxcribe.ico"),
)

collect = COLLECT(
    exe,
    cli_exe,
    gui_analysis.binaries,
    gui_analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Voxcribe",
)
