# Manual checks

These checks need a real microphone or a real Whisper model, so they are not
part of the default test suite. The automated suite uses a fake microphone and a
fake model.

## Environment

- Windows 11, Python 3.12.10, clean `.venv` created from that interpreter
- `faster-whisper 1.2.1`, `ctranslate2 4.9.5`, `sounddevice 0.5.6`, NumPy 2.6.0
- Model: `tiny` (downloaded on the first run to the Hugging Face cache)
- Samples: two public recordings from Wikimedia Commons, decoded to 16 kHz mono
  PCM WAV with PyAV
  - English: Harvard sentences (`Speech 12dB opus 2kbps.opus`), about 11 s
  - Persian: `Ashanee.ogg`, first 20 s (a 1977 lecture recording)
- Microphone: built-in microphone array

## Phase 1 checks (2026-12-29)

```bash
voxcribe devices
voxcribe --model tiny transcribe en.wav --language en
voxcribe --model tiny transcribe fa.wav --language fa
voxcribe --model tiny transcribe en.wav          # automatic detection
VOXCRIBE_AUDIO__CHUNK_SECONDS=30 voxcribe --model tiny transcribe fa.wav
```

| Check | Result |
| --- | --- |
| `voxcribe devices` | Listed the built-in microphone array and other inputs |
| English, `--language en` | English text |
| Persian, `--language fa` | Persian script text |
| English, automatic detection, 30 s chunk | Detected `en` |
| Persian, automatic detection, 30 s chunk | Detected `fa` |
| Persian, automatic detection, 4 s chunks | Unstable: `vi`, `ar`, `ja` on some chunks |

## Phase 2 checks (2026-12-29)

The live pipeline was checked in two ways.

### Real microphone

```bash
voxcribe --model tiny --log-level INFO mic --seconds 3
```

Observed log: capture started, model loading ran on the worker thread
(1.8 s), session started, then at three seconds capture stopped and the session
stopped with `chunks dropped=0`. No text was produced because the room was
silent. This checks the hardware path and the shutdown path, not speech quality.
No human speech was dictated in this check.

### Simulated live stream with the real model

A temporary script streamed the sample WAV files into `TranscriptionSession`
through a capture stand-in, four times faster than real time, with 4-second
chunks and model `tiny`. Each configuration ran in a fresh process.

| Run | Result |
| --- | --- |
| English, `--language en` | 2 updates, `en` at p=1.00, clean stop, transcript matched |
| English, automatic | Chunk 0 detected `sv` at p=0.25, so the reported language stayed `unknown`; chunk 1 detected `en` at p=0.99 and locked `en` |
| Persian, `--language fa` | 3 updates, `fa` at p=1.00 each, transcript in Persian script, clean stop |
| Persian, automatic | 4-second chunks detected `vi` (0.62), `ar` (0.70) and `ja` (0.37); all are unsupported, so the reported language stayed `unknown` and the text was unusable |

Observations:

- The stabilization rule worked as designed: a weak or unsupported detection did
  not change the reported language, and a strong supported detection locked it.
- Persian automatic detection on noisy 4-second chunks is not reliable with the
  `tiny` model. Configured `fa` works. Better chunking and detection is Phase 4
  work.
- Inference time was 1.0-3.5 s per 4-second chunk on this machine, but the cold
  first chunk took 5-13 s under load. In one run the worker was still busy after
  the 10 s stop timeout, so `stop()` abandoned the queued chunks. The chunk in
  progress still finished and produced one last update. Python cannot interrupt
  a running inference call, so `stop()` waits at most for the current chunk.

## Phase 3 checks (2026-12-29)

### Window and live session

`voxcribe-gui` was started with `VOXCRIBE_TRANSCRIPTION__MODEL_SIZE=tiny` and
driven through the window controls.

| Step | Observation |
| --- | --- |
| Open window | Idle state, Start enabled, Stop, Copy and Clear disabled, transcript placeholder shown |
| Press Start Recording | Status changed to Recording with a red dot, Start disabled, Stop enabled. The window stayed responsive while the model loaded |
| Speak-free ambient audio | Transcript lines appeared one chunk at a time, Copy became enabled, Clear stayed disabled while recording, language moved from Detecting to English |
| Press Stop Recording | Processing indicator showed briefly, then Idle, Start enabled, Stop disabled, Clear enabled, transcript kept, message `Stopped. The transcript is ready to copy.` |
| Close window | Process exited and the microphone was released (no process left running) |

The ambient audio came from the room and the speakers, so the text mixed
languages. No human speech was dictated into the window.

### Persian and English rendering

A small temporary script filled the transcript area with four lines (English,
Persian, Persian with an English word, Persian followed by English) and saved
the window as an image. The image showed English lines left aligned, Persian
lines right aligned and in the correct letter forms, and the mixed words in
logical order. The final period of a line that ends in English inside a Persian
paragraph appeared at the left edge, as expected from the bidi rule.

The offscreen Qt platform on this machine has no usable font database, so
screenshots for visual checks were taken with the normal Windows platform.
Automated tests check block direction only; they do not compare glyphs.

## Phase 4 checks (2026-12-29)

### Automated quality measurement

A 42-second Windows text-to-speech English sample was transcribed with model
`tiny`, CPU, beam size 5, through `TranscriptionHarness` (the same engine,
chunker, tracker and transcript rules as the live pipeline). The reference text
had 99 words. Word error rate (WER) used the tool's normalization.

| Chunk | Overlap | Prompt | WER | Wall | Inference |
| --- | --- | --- | --- | --- | --- |
| 4.0 s | 0.0 s | off | 0.040 | 18.4 s | 16.6 s |
| 4.0 s | 1.0 s | off | 0.232 | 24.1 s | 22.7 s |
| 3.0 s | 0.75 s | off | 0.202 | 33.1 s | 30.3 s |
| 2.0 s | 0.5 s | off | 0.182 | 49.3 s | 47.5 s |
| 4.0 s | 0.0 s | on | 0.040 | 19.9 s | 18.5 s |
| 6.0 s | 0.0 s | on | 0.091 | 15.8 s | 14.4 s |

The run exposed one real defect: `TranscriptionHarness.transcribe_samples`
pushed the whole file before reading the queue, so files longer than
`max_pending_chunks * chunk_seconds` lost chunks silently (9 of 11 in the first
run). The harness now pushes capture-sized blocks and transcribes chunks while
audio is still arriving; a test checks that a long file reaches the engine
complete even with `max_pending_chunks=1`.

### What was not measured

- No Persian sample was recorded for this phase, so Persian WER is not measured.
  The script fallback is covered by unit tests only (unsupported audio detection
  `vi`/`ja` plus Persian-script text gives `fa`).
- No mixed-language recording was made. The majority-script rule and the switch
  confirmations are covered by unit tests.
- The window's new model and language selectors and the "Pipeline delay" status
  were checked by the automated GUI tests, not by hand.

Text-to-speech audio is clean and single-speaker. It is a fair basis for
comparing settings, not for claiming real-world accuracy.
