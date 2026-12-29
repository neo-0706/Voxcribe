# Manual checks (Phase 1)

These checks need a real microphone or a real Whisper model, so they are not
part of the default test suite. The automated suite uses a fake microphone and a
fake model.

## Environment used for the 2026-12-29 run

- Windows 11, Python 3.12.10, clean `.venv` created from that interpreter
- `faster-whisper 1.2.1`, `ctranslate2 4.9.5`, `sounddevice 0.5.6`, NumPy 2.6.0
- Model: `tiny` (downloaded on the first run to the Hugging Face cache)
- Samples: two public recordings from Wikimedia Commons, decoded to 16 kHz mono
  PCM WAV with PyAV
  - English: Harvard sentences (`Speech 12dB opus 2kbps.opus`), about 11 s
  - Persian: `Ashanee.ogg`, first 20 s (a 1977 lecture recording)

Reproduce with any clear speech samples:

```bash
voxcribe devices
voxcribe --model tiny transcribe en.wav --language en
voxcribe --model tiny transcribe fa.wav --language fa
voxcribe --model tiny transcribe en.wav          # automatic detection
voxcribe --model tiny transcribe fa.wav          # automatic detection
VOXCRIBE_AUDIO__CHUNK_SECONDS=30 voxcribe --model tiny transcribe fa.wav
```

## Results

| Check | Result |
| --- | --- |
| `voxcribe devices` | Lists the built-in microphone array and other input devices |
| English, `--language en` | English text, e.g. "The boots can now slide on the smooth planks..." |
| Persian, `--language fa` | Persian script text |
| English, automatic detection, 30 s chunk | Detected `en`, English text |
| Persian, automatic detection, 30 s chunk | Detected `fa`, Persian script text |
| Persian, automatic detection, 4 s chunks | Unstable: `vi`, `ar`, `ja` on some chunks |

Notes:

- The `tiny` model gives rough text on noisy audio. The point of these checks is
  that the pipe works, the language is reported and the script is correct, not
  that the transcript is clean. Use `small` or larger for usable text quality.
- Short chunks make Whisper language detection unstable. With 4 s chunks the
  1977 Persian lecture was partly detected as `vi`, `ar` or `ja`. With a single
  30 s chunk detection was correct. This is a Phase 4 (language intelligence)
  concern; Phase 1 only reports the detected language per chunk.
- Live microphone capture was not exercised automatically. Run
  `voxcribe mic --seconds 15 --language en` to check it on your hardware.
