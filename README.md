# Voxcribe

Voxcribe turns live microphone speech into text on your own computer. It
supports Persian and English, with automatic language detection.

This repository is at **Phase 1: Core Foundation**. There is no desktop window
yet. Phase 1 gives you configuration, microphone capture, audio chunking, a
Faster-Whisper recognition engine and a small command line harness.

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
voxcribe devices                 # list microphones
voxcribe mic --seconds 15        # live transcription for 15 seconds
voxcribe transcribe speech.wav   # transcribe a PCM WAV file
voxcribe transcribe fa.wav --language fa
voxcribe transcribe en.wav --language en --model small
python -m voxcribe transcribe speech.wav   # same as the console script
```

Leave out `--language` to use automatic detection.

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
| `VOXCRIBE_LOGGING__LEVEL` | `INFO` | Log level |
| `VOXCRIBE_LOGGING__FORMAT` | `text` | `text` or `json` |

Logs never contain transcript text at INFO level.

## Project layout

```
src/voxcribe/
    audio/          capture.py, buffer.py, processing.py
    transcription/  engine.py (Faster-Whisper adapter)
    core/           harness.py, audio_io.py
    config/         settings.py, logging.py
    cli.py
tests/unit/         fast tests, no microphone and no model download
tests/integration/  harness wiring and opt-in real-model checks
docs/               Voxcribe_SRS.md
```

## Tests and checks

```bash
pytest
ruff check .
ruff format --check .
```

Unit tests use a fake microphone and a fake Whisper model, so they need no
hardware and no network.

## Manual checks

These steps need a real microphone and a model download. They are not part of
the default test suite.

1. `voxcribe devices` lists your microphone.
2. `voxcribe mic --seconds 10 --language en` prints English text while you speak.
3. `voxcribe mic --seconds 10 --language fa` prints Persian text.
4. `voxcribe transcribe sample_fa.wav --language fa` and
   `voxcribe transcribe sample_en.wav --language en` print correct text.
5. `voxcribe transcribe sample_en.wav` (no `--language`) reports `en` in the
   `[language]` prefix.

The first run downloads the model (about 500 MB for `small`). Later runs use the
cache. Recognition speed depends on the model size, the CPU/GPU and the chunk
settings.

## Known limitations (Phase 1)

- Chunks are transcribed one after another. There is no session object, no
  incremental transcript events and no partial-text handling; that is Phase 2.
- The `mic` command stops only after `--seconds` or Ctrl+C.
- Overlap is supported but duplicate words at chunk boundaries are not removed yet.
- Language detection runs per chunk, so mixed Persian-English speech can switch
  languages between chunks.
- The engine is CPU-first (`compute_type=int8`). GPU use needs a suitable
  CTranslate2 build and `VOXCRIBE_TRANSCRIPTION__DEVICE=cuda`.
