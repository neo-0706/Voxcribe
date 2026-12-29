# Voxcribe

Voxcribe turns live microphone speech into text on your own computer. It
supports Persian and English, with automatic language detection.

This repository is at **Phase 3: Desktop GUI**. A PySide6 window starts and
stops the live pipeline, shows the transcript while you speak, and copies it to
the clipboard. The command line harness from Phase 2 is still available.

## Requirements

- Python 3.12
- Windows, macOS or Linux (the first packaged release targets Windows)
- A microphone for live checks
- Internet access on the first run, to download the Whisper model

## Install

```bash
py -3.12 -m venv .venv
.venv/Scripts/activate        # Windows; use source .venv/bin/activate elsewhere
pip install -e ".[dev]"
```

Recognition runs locally. Voxcribe sends no audio to a cloud service.

## Use

```bash
voxcribe-gui                     # open the desktop window
voxcribe gui                     # same window, with the usual options
python -m voxcribe.gui           # same window

voxcribe devices                 # list microphones
voxcribe mic                     # live transcription until Ctrl+C
voxcribe mic --seconds 15        # live transcription for 15 seconds
voxcribe mic --language fa       # force Persian
voxcribe transcribe speech.wav   # transcribe a PCM WAV file
python -m voxcribe mic           # same as the console script
```

Leave out `--language` to use automatic detection. In live mode each chunk is
printed as `[language] text`.

## Desktop window

`voxcribe-gui` opens one window with:

- Start Recording, Stop Recording, Copy Transcript and Clear Transcript.
- Recording status, audio processing status and detected language.
- A large read-only transcript area. Text is selectable, and chunks are
  appended as they arrive.
- One message line for progress and errors in plain language. Details go to the
  log.

The window does not record on its own. Press Start Recording to begin. Model
loading happens on the pipeline worker thread, so the window stays responsive.
Closing the window stops the recording and releases the microphone.

### GUI threading

The window never runs audio capture or recognition itself:

```
GuiController  --start/stop on a 1-thread pool-->  TranscriptionSession
      ^                                                   |
      |  queued Qt signal (worker thread -> main thread)  |
      +----------------- events from EventBus -----------+
```

- `GuiController` creates a fresh `TranscriptionSession` for each recording and
  subscribes to its events.
- The listener only emits a Qt signal. The controller handles it on the main
  thread, updates state, and emits plain signals that the window renders.
- One recording at a time. Start and Stop are disabled in states where they do
  not apply, and rapid clicks are ignored by the controller too.
- Stop runs on the pool thread because it can wait for the last chunk.

### Persian and English in the transcript

Each chunk is one paragraph in `QPlainTextEdit`. Paragraph direction comes from
first strong letter of the chunk text, with the detected language as a
fallback. Persian paragraphs are right to left and English paragraphs are left
to right. Inside a paragraph Qt applies the Unicode bidirectional algorithm, so
mixed words stay in order.

Limitation: direction is chosen per chunk, not per word. Persian and English
sentences inside one chunk are laid out by the bidi rule from the paragraph
direction. Punctuation at the end of an English phrase inside a Persian
paragraph can appear on the left, which is normal bidi behaviour.

To change the model or language for the window, set the same environment
variables as the CLI, for example `VOXCRIBE_TRANSCRIPTION__MODEL_SIZE=tiny` or
`VOXCRIBE_TRANSCRIPTION__LANGUAGE=fa`, or pass `--model` and `--language` to
`voxcribe gui`.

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
3. `RecognitionWorker` runs on its own thread. It loads the model once, then
   transcribes chunks one at a time. A chunk that fails recognition produces a
   `RecognitionError` event and the worker continues with the next chunk.
4. `TranscriptManager` appends the text in order and removes words repeated at a
   chunk boundary, for example because of audio overlap.
5. `TranscriptionSession` owns the capture stream, the chunker, the worker and
   the transcript. It sends events to subscribers.

### Queue overflow policy

The chunk queue is bounded by `VOXCRIBE_AUDIO__MAX_PENDING_CHUNKS` (default 8,
about 32 seconds of audio at the default 4-second chunk). When the queue is full,
the oldest queued chunk is dropped and `dropped_chunks` is incremented. Audio
capture is never blocked. Dropped audio is lost from the transcript, and the
count is reported in each `TranscriptUpdate`.

### Stop policy

`session.stop()` stops capture first, so no more audio arrives. Then:

- `drain=True` (default): the leftover partial chunk is processed, and the
  worker finishes every queued chunk before it exits.
- `drain=False`: queued audio is discarded. The chunk in progress is finished,
  then the worker exits.

The worker thread is joined with a timeout and the audio stream is released. No
thread is killed, and no stream is left open.

### Events

`TranscriptionSession.subscribe(listener)` returns an unsubscribe function.
Listeners receive plain data classes from `voxcribe.core.events`:

| Event | Meaning |
| --- | --- |
| `SessionStateChanged` | `idle`, `starting`, `running`, `stopping`, `stopped` or `failed` |
| `RecognitionStarted` | The worker started one chunk (sequence id and audio length) |
| `TranscriptUpdate` | Committed text, full transcript, language, confidence, timings |
| `RecognitionError` | One chunk failed; the session continues |
| `SessionError` | Fatal error, for example a model load failure |

Listeners run on the session or worker thread. The GUI phase must forward them
to the Qt main thread with a queued signal.

`session.transcript.text` gives the complete transcript at any time.

### Language detection

Whisper detects a language for each chunk. `LanguageTracker` keeps the reported
language steady:

- A configured language (`fa` or `en`) always wins and is also passed to the
  model.
- In automatic mode only supported languages (`fa`, `en`) can set the language.
- A chunk must have at least `language_min_chunk_seconds` of audio and at least
  `language_min_probability` confidence to change the language.
- A change needs `language_switch_confirmations` reliable chunks in a row.

`TranscriptUpdate.language` is the stabilized language;
`TranscriptUpdate.detected_language` is the raw result for that chunk. This is
chunk-level detection, not word-level mixed-language detection.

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
| `VOXCRIBE_LOGGING__LEVEL` | `INFO` | Log level |
| `VOXCRIBE_LOGGING__FORMAT` | `text` | `text` or `json` |

Logs never contain transcript text at INFO level.

## Project layout

```
src/voxcribe/
    audio/          capture.py, buffer.py, processing.py
    transcription/  engine.py (Faster-Whisper), language.py (stabilization)
    core/           session.py, worker.py, events.py, transcript.py,
                    harness.py, audio_io.py
    gui/            app.py, main_window.py, controller.py, transcript_view.py,
                    state.py, messages.py, style.py
    config/         settings.py, logging.py
    cli.py
tests/unit/         fast tests, no microphone and no model download
tests/integration/  pipeline wiring and opt-in real-model checks
docs/               SRS.md, manual-checks.md
```

## Tests and checks

```bash
pytest
ruff check .
ruff format --check .
```

Unit tests use a fake microphone, a fake engine and in-memory audio, so they
need no hardware and no network. GUI tests run with Qt's offscreen platform
(`QT_QPA_PLATFORM=offscreen`, set in `tests/conftest.py`).

## Manual checks

These steps need a real microphone and a model download. Details and recorded
results are in `docs/manual-checks.md`.

1. `voxcribe devices` lists your microphone.
2. `voxcribe mic --seconds 15 --language en` prints English text while you speak.
3. `voxcribe mic --seconds 15 --language fa` prints Persian text.
4. `voxcribe mic --seconds 20` prints the detected language for each chunk.
5. `voxcribe transcribe sample_en.wav` reports the language and the text.

The first run downloads the model (about 500 MB for `small`). Later runs use the
cache.

## Known limitations (Phase 3)

- The window has no settings screen. Change the model and language through
  environment variables or `voxcribe gui --model ... --language fa`.
- Transcript direction is chosen per chunk, not per word (see above).
- There is no partial text and no undo after Clear; Clear asks once.
- One session runs at a time and there is no history of past recordings.
- The model loads when the first recording starts, so the first chunk waits for
  the load. Later recordings reuse the loaded model.

## Known limitations (Phase 2)

- Chunks are processed one at a time. There is no partial (provisional) text; text
  is committed when a chunk finishes. `TranscriptUpdate.provisional` exists for
  later use and is always `False` now.
- Overlap de-duplication compares words at chunk boundaries only. It cannot fix
  text that Whisper changed between two chunks.
- Language detection is per chunk. Mixed Persian-English speech can still switch
  between chunks, and very short chunks are ignored for switching.
- The `mic` command has no interactive controls. Stop it with Ctrl+C or
  `--seconds`.
- Latency is at least one chunk. Smaller chunks reduce latency and can reduce
  accuracy.
- No CI workflow yet (Phase 5).
