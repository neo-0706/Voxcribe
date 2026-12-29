# Release guide

This guide covers building, verifying and tagging a Voxcribe Windows release.
It follows `docs/SRS.md` Phase 5.

## Release checklist

1. `main` is clean and all changes are merged.
2. `python -m pytest` passes; `python -m ruff check .` and
   `python -m ruff format --check .` are clean.
3. CI (`.github/workflows/ci.yml`) is green on `main`.
4. The version in `pyproject.toml` is correct.
5. The Windows package builds from the documented command.
6. The packaged application starts, loads a model, transcribes and stops (see
   below).
7. `docs/manual-checks.md` has the latest verification results.
8. Tag the release and push the tag. Do not attach model weights.

## Build

Requirements: Windows 10/11, 64-bit Python 3.12, and a virtual environment with
the project and build tools:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -e ".[dev,build]"
```

Build with checks (Ruff and tests run first):

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

Or call PyInstaller directly:

```powershell
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging\voxcribe.spec
```

`packaging/voxcribe.spec` decides what goes into the build:

- PySide6 GUI and its plugins, with unneeded Qt modules excluded.
- Faster-Whisper and its Silero VAD asset, CTranslate2 DLLs, ONNX Runtime,
  tokenizers, PyAV/FFmpeg libraries, sounddevice PortAudio.
- The application icon and code.

It does not include: the development environment, tests, Ruff, pytest, model
weights, or generated audio. The output is one folder:

```
dist/Voxcribe/
    Voxcribe.exe          windowed desktop application
    voxcribe-cli.exe      console tool (devices, mic, transcribe)
    _internal/            Python runtime, Qt, native libraries, app code
```

One-folder was chosen over one-file. The native libraries and the Whisper model
are loaded from disk at start and on the first recording. A one-file build
unpacks the whole runtime on every start, which adds several seconds and can be
blocked by antivirus tools.

## Verify the build

Automated parts:

```powershell
# 1. Desktop window starts and stays open, log is written
$env:VOXCRIBE_TRANSCRIPTION__MODEL_SIZE = "tiny"
$p = Start-Process -FilePath "dist\Voxcribe\Voxcribe.exe" -PassThru
Start-Sleep -Seconds 8
$p.MainWindowTitle            # Voxcribe - Live Speech to Text
Get-Content "$env:LOCALAPPDATA\Voxcribe\logs\voxcribe.log" -Tail 3
Stop-Process -Id $p.Id

# 2. Packaged transcription without a microphone (English and Persian WAV)
dist\Voxcribe\voxcribe-cli.exe --model tiny transcribe en.wav
dist\Voxcribe\voxcribe-cli.exe --model tiny transcribe fa.wav --language fa
dist\Voxcribe\voxcribe-cli.exe --model tiny transcribe fa.wav
```

The first packaged run of a model needs internet access for the download. Later
runs work offline from `%USERPROFILE%\.cache\huggingface`.

Manual parts (need a microphone and a person):

1. Start `Voxcribe.exe`, press Start, speak English and Persian, press Stop.
2. Confirm the text appears, direction is right, Copy works and Clear asks once.
3. Close the window during a recording; the process must exit and the
   microphone must be released.
4. Start and stop three times in a row; the model must load only once.

A clean machine check needs a second Windows PC without Python or the project.
Copy `dist\Voxcribe` to it and repeat the checks above. Record the result in
`docs/manual-checks.md`. Without such a machine, say so; do not claim it.

## Model management in the package

- Models download on first use into the Hugging Face cache. The package itself
  has no weights.
- A missing model or a failed download shows "The speech model could not be
  loaded..." in the window and the reason in the log.
- The model is loaded once per selection and reused for later recordings. A
  model change creates a new engine.
- Offline use works after the first download of that model.

## Logging

The windowed executable has no console. It writes a rotating log (1 MB, three
backups) to `%LOCALAPPDATA%\Voxcribe\logs\voxcribe.log`. `VOXCRIBE_LOGGING__LEVEL`
changes the level and `VOXCRIBE_LOGGING__FILE` changes the path. The console
executable and the source commands keep logging to standard error.

## Tagging

```bash
git tag -a v0.1.0 -m "Voxcribe 0.1.0"
git push origin v0.1.0
```

Create a GitHub Release only after the tag points at a verified build. The
`.github/workflows/package-windows.yml` workflow runs on `v*` tags and uploads
the one-folder package as an artifact; it does not publish a release by itself.
