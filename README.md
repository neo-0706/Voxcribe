# Voxcribe

Voxcribe turns live microphone speech into text on your own computer. It
supports Persian and English, with automatic language detection. Everything
runs locally: no audio leaves the machine.

This repository is at **Phase 5: Quality, packaging and release**. It contains a
PySide6 desktop window, a live transcription pipeline, a command line tool, a
Windows one-folder build, automated tests and CI workflows.

## Features

- Live transcription from the microphone with Start and Stop controls.
- Persian right-to-left and English left-to-right text in one transcript, with
  per-chunk direction.
- Automatic language detection, or a fixed Persian or English mode.
- Mixed-language handling: the language is stabilized across chunks and the
  script of the text is used when the audio detection is uncertain.
- Copy the whole transcript to the clipboard, and clear it after a confirmation.
- Model and language selectors in the window, plus a pipeline delay indicator.
- Actionable error messages for microphone, model and recognition problems.
- Local recognition with Faster-Whisper. No account, no cloud, no telemetry.

Supported languages: Persian (`fa`) and English (`en`). Other languages are out
of scope; the tracker reports them as unknown.

## Requirements

- Windows 10 or 11 (the packaged release targets Windows). The code also runs on
  macOS and Linux from source.
- 64-bit Python 3.12 for development.
- A microphone.
- About 500 MB of disk for the `small` model, or 75 MB for `tiny`.
- Internet access on the first run of a model. Later runs use the local cache.

## Install from source

```bash
py -3.12 -m venv .venv
.venv/Scripts/activate        # Windows; use source .venv/bin/activate elsewhere
pip install -e ".[dev]"
```

## Launch

```bash
voxcribe-gui                     # open the desktop window
voxcribe gui                     # same window, with the usual options
python -m voxcribe.gui           # same window

voxcribe devices                 # list microphones
voxcribe mic                     # live transcription until Ctrl+C
voxcribe mic --seconds 15        # live transcription for 15 seconds
voxcribe mic --language fa       # force Persian
voxcribe transcribe speech.wav   # transcribe a PCM WAV file
```

Leave out `--language` to use automatic detection.

## Use the desktop window

1. Choose a **Model** and a **Language**. Automatic works for both languages.
   Both choices apply to the next recording and are locked while one runs.
2. Press **Start Recording** (Ctrl+R). The first recording loads the model; this
   takes a few seconds and the window stays responsive.
3. Speak. Text appears chunk by chunk, about one chunk (4 seconds) behind.
4. Press **Stop Recording** (Ctrl+.) and wait for the state to return to Idle.
5. Press **Copy Transcript** (Ctrl+Shift+C) to copy everything, or
   **Clear Transcript** to delete it after a confirmation.

The status bar shows recording state, audio processing, detected language and
pipeline delay. "Pipeline delay" is the queued audio behind the model, in whole
chunks. Closing the window stops the recording and releases the microphone.

## Models and offline use

- The model name comes from `VOXCRIBE_TRANSCRIPTION__MODEL_SIZE` (default
  `small`). The window selector overrides it for the next recording.
- On the first recording Faster-Whisper downloads the model into the Hugging Face
  cache (`%USERPROFILE%\.cache\huggingface`). A message says the model is loading,
  and a failure shows a plain-language error with the details in the log.
- After the first download the same model loads from disk and works offline.
  Changing the model needs its own first download.
- The model loads once per selection and is reused for later recordings. A model
  change creates a new engine; the old one is released.
- Model weights are **not** included in the packaged application.

Logs for the packaged window are written to
`%LOCALAPPDATA%\Voxcribe\logs\voxcribe.log` (rotating, three backups). Logs never
contain transcript text at INFO level.

## Windows package

A one-folder PyInstaller build is provided. One-folder is chosen because
CTranslate2, ONNX Runtime, FFmpeg libraries and Qt load shared libraries from
disk; one-file would unpack them on every start and make model loading slower and
less reliable.

```powershell
# with the project virtual environment ready
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

The script runs Ruff and the tests first, then builds with the checked-in spec:

```powershell
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging\voxcribe.spec
```

Results:

- `dist\Voxcribe\Voxcribe.exe` — windowed desktop application.
- `dist\Voxcribe\voxcribe-cli.exe` — console tool (`devices`, `mic`,
  `transcribe file.wav`). It has a different name because Windows treats
  `Voxcribe.exe` and `voxcribe.exe` as the same file.
- `dist\Voxcribe\_internal\` — Python, Qt plugins, CTranslate2, ONNX Runtime,
  FFmpeg libraries, sounddevice PortAudio and the application code.

Copy the whole `dist\Voxcribe` folder to another 64-bit Windows machine. Do not
copy only the exe. The build does not contain model weights and does not need the
development virtual environment. See `docs/RELEASE.md` for the release checklist.

## Configuration

Settings come from environment variables with the `VOXCRIBE_` prefix, or from a
`.env` file. Nested values use a double underscore.

| Variable | Default | Meaning |
| --- | --- | --- |
| `VOXCRIBE_AUDIO__SAMPLE_RATE` | `16000` | Capture sample rate |
| `VOXCRIBE_AUDIO__CHANNELS` | `1` | Channel count |
| `VOXCRIBE_AUDIO__BLOCK_SECONDS` | `0.1` | Duration of one capture callback block |
| `VOXCRIBE_AUDIO__CHUNK_SECONDS` | `4.0` | Duration of one recognition chunk |
| `VOXCRIBE_AUDIO__OVERLAP_SECONDS` | `0.0` | Audio repeated from the previous chunk |
| `VOXCRIBE_AUDIO__MAX_PENDING_CHUNKS` | `8` | Queue size before old audio is dropped |
| `VOXCRIBE_AUDIO__DEVICE` | unset | Input device name or index |
| `VOXCRIBE_TRANSCRIPTION__MODEL_SIZE` | `small` | Whisper model size or local path |
| `VOXCRIBE_TRANSCRIPTION__DEVICE` | `cpu` | `cpu` or `cuda` |
| `VOXCRIBE_TRANSCRIPTION__COMPUTE_TYPE` | `int8` | CTranslate2 compute type |
| `VOXCRIBE_TRANSCRIPTION__LANGUAGE` | unset (auto) | `fa` or `en` |
| `VOXCRIBE_TRANSCRIPTION__BEAM_SIZE` | `5` | Beam search width |
| `VOXCRIBE_TRANSCRIPTION__DOWNLOAD_ROOT` | unset | Model cache directory |
| `VOXCRIBE_TRANSCRIPTION__LANGUAGE_MIN_PROBABILITY` | `0.6` | Confidence needed to change language |
| `VOXCRIBE_TRANSCRIPTION__LANGUAGE_MIN_CHUNK_SECONDS` | `1.0` | Audio needed to change language |
| `VOXCRIBE_TRANSCRIPTION__LANGUAGE_SWITCH_CONFIRMATIONS` | `2` | Agreeing chunks before a switch |
| `VOXCRIBE_TRANSCRIPTION__CONTEXT_PROMPT` | `false` | Give the previous transcript as context |
| `VOXCRIBE_TRANSCRIPTION__CONTEXT_PROMPT_CHARS` | `200` | Maximum context characters |
| `VOXCRIBE_TRANSCRIPTION__SILENCE_RMS_THRESHOLD` | `0.0005` | Quieter chunks skip inference |
| `VOXCRIBE_STOP_TIMEOUT_SECONDS` | `30` | How long Stop waits for the chunk in progress |
| `VOXCRIBE_LOGGING__LEVEL` | `INFO` | Log level |
| `VOXCRIBE_LOGGING__FORMAT` | `text` | `text` or `json` |
| `VOXCRIBE_LOGGING__FILE` | unset | Log file; a packaged window sets one by default |

## How the live pipeline works

```
sounddevice callback  ->  AudioChunker  ->  queue  ->  RecognitionWorker  ->  events
   (audio thread)        (audio thread)   (bounded)     (worker thread)        |
                                                                    TranscriptManager
```

1. The sounddevice callback copies a block and calls `chunker.push`. It never
   runs inference and never waits on a queue.
2. `AudioChunker` joins blocks into fixed-size chunks and puts them on a bounded
   queue.
3. `RecognitionWorker` loads the model once on its own thread and transcribes
   chunks one at a time. Silent chunks are skipped before inference. A failed
   chunk produces a `RecognitionError` and the worker continues.
4. `TranscriptManager` appends text in order and removes a repeated suffix and
   prefix at the chunk boundary.
5. `TranscriptionSession` owns the stream, chunker, worker and transcript, and
   sends events to subscribers.

Each recording uses a fresh transcript and a fresh session. The GUI never runs
capture or recognition on the main thread; `GuiController` forwards pipeline
events with a queued Qt signal.

### Queue overflow and stop policy

- When the queue is full, the oldest queued chunk is dropped and the count is
  reported; capture is never blocked.
- `stop()` stops capture first, then waits up to
  `stop_timeout_seconds` for the chunk in progress and the queued chunks. Audio
  that is still queued after that limit is abandoned, and the window says so.
  A smaller model stops faster.
- Closing the window stops the session and releases the microphone.

### Language detection

Whisper detects a language per chunk. `LanguageTracker` keeps the result stable:

- A fixed language always wins and is passed to the model.
- An unsupported audio detection (for example `ar` or `vi` for Persian) falls
  back to the script of the text: Latin gives `en`, Arabic script gives `fa`.
- A change needs enough audio, enough confidence and
  `language_switch_confirmations` agreeing chunks in a row.
- The reported language stays `unknown` (shown as "Detecting") until a reliable
  chunk locks it.

This is chunk-level detection. Mixed speech keeps the majority language of a
chunk; the model cannot tag each word.

## Performance expectations

Measured on this development machine (CPU, `int8`, model `tiny`, 42-second
English sample): transcription ran about 2.3 times faster than real time, with
about 1.5-1.7 seconds of inference per 4-second chunk. The first chunk is slower
because it loads the model.

- `tiny`: fastest, lower accuracy.
- `small` (default): slower than real time on a CPU-only machine; a 4-second
  chunk can take several seconds, so the pipeline delay grows.
- `base`: a middle choice.
- CUDA (`VOXCRIBE_TRANSCRIPTION__DEVICE=cuda`) is supported by CTranslate2 but
  was not tested for this release.

No real-time guarantee is made. The delay indicator shows when the machine
cannot keep up.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| "The microphone could not be used" | Check Windows microphone privacy settings and that no other app holds the device. Run `voxcribe devices` to see inputs. |
| "The speech model could not be loaded" | Check the internet connection for the first download, the model name, and free disk space. Model details are in the log. |
| Start does nothing | Wait for the current state; Start is disabled while recording or stopping. |
| Text appears late | Use a smaller model. The delay indicator shows the backlog. |
| Stop takes a long time | A chunk is still transcribing. Raise `VOXCRIBE_STOP_TIMEOUT_SECONDS` to keep more audio, or use a smaller model. |
| Packaged app shows no errors | Read `%LOCALAPPDATA%\Voxcribe\logs\voxcribe.log`. |
| Antivirus warns about the exe | The build is unsigned. Add an exclusion or build locally. |

## Tests and CI

```bash
pytest
ruff check .
ruff format --check .
```

Unit tests use a fake microphone, a fake engine and in-memory audio, so they need
no hardware and no network. GUI tests use Qt's offscreen platform. Real-model
tests are opt-in: `VOXCRIBE_RUN_INTEGRATION=1` with sample WAV paths.

CI lives in `.github/workflows/ci.yml` (Windows, Python 3.12: configuration
check, Ruff, format check, pytest). `.github/workflows/package-windows.yml`
builds and smoke-tests the one-folder package on demand or for `v*` tags, and
uploads it as an artifact. Neither workflow downloads a Whisper model.

Manual checks with a real microphone and model are recorded in
`docs/manual-checks.md`. Recognition quality measurement is described in
`docs/evaluation.md` and uses `tools/evaluate_quality.py`.

## Project layout

```
src/voxcribe/
    audio/          capture.py, buffer.py, processing.py
    transcription/  engine.py (Faster-Whisper), language.py (stabilization)
    core/           session.py, worker.py, events.py, transcript.py,
                    harness.py, audio_io.py
    gui/            app.py, main_window.py, controller.py, transcript_view.py,
                    state.py, messages.py, style.py, assets/voxcribe.ico
    config/         settings.py, logging.py
    cli.py
packaging/          voxcribe.spec, build_windows.ps1
tools/              evaluate_quality.py
tests/unit/         fast tests, no microphone and no model download
tests/integration/  pipeline wiring and opt-in real-model checks
docs/               SRS.md, manual-checks.md, evaluation.md, RELEASE.md
```

## Known limitations

- Language is reported per chunk, not per word. Mixed speech keeps the previous
  language until the switch confirmations agree.
- Persian and Arabic share a script, so Arabic speech is reported as `fa`.
- Chunk boundaries can still drop or alter a word; text is committed per chunk,
  not word by word.
- Overlap is not recommended: it made results worse in measurement.
- The window has two recognition settings (model, language). Chunk size, overlap
  and the other options need environment variables.
- The packaged build is not code-signed, and clean-machine verification was done
  on the build machine, not on a separate PC.
- Only CPU was measured for this release.
- No partial (provisional) text and no history of past recordings.
