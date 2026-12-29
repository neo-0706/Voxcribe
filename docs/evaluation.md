# Recognition quality evaluation

`tools/evaluate_quality.py` measures word error rate (WER), chunk count and
processing time for one WAV file and one reference text. It runs the real
engine, so it is not part of the automated test suite.

```bash
python tools/evaluate_quality.py samples/en.wav --reference samples/en.txt \
    --model tiny --chunk 4.0 --overlap 0.0 --show-text
```

## What it measures

- **WER**: word-level edit distance divided by the number of reference words,
  after case folding, Persian letter folding, punctuation removal and whitespace
  collapse. Lower is better.
- **Chunks**: committed updates, after boundary de-duplication.
- **Inference time**: sum of the engine time reported per chunk.
- **Wall time** and **speed**: the whole run, and audio seconds per wall second.

WER is an automated comparison of word sequences. It does not measure
punctuation, capitalization, layout, direction or which language a word belongs
to. Those stay subjective manual checks (see `docs/manual-checks.md`).

## Samples

No audio is stored in this repository, because model files and generated audio
datasets must not be committed. Use your own recordings with a written reference:

- English: 30-60 seconds of clear speech with sentence pauses, numbers and a few
  technical terms. A text-to-speech voice is acceptable for pipeline and timing
  checks, but it is not a substitute for human speech.
- Persian: 30-60 seconds of natural Persian. Include a sentence with an English
  technical term.
- Mixed: Persian sentences with English terms, and English sentences with Persian
  names or words.

Record with the same microphone you use in practice. Convert to 16 kHz mono PCM
WAV if the tool rejects the file.

## Phase 4 measurements

Environment: Windows 11, Python 3.12, `faster-whisper` 1.2.1, model `tiny`,
`int8`, CPU, beam size 5. Sample: Windows text-to-speech English, 42 seconds,
99 reference words, single speaker, no noise.

| Chunk | Overlap | Prompt | WER | Wall | Inference | Audio used |
| --- | --- | --- | --- | --- | --- | --- |
| 4.0 s | 0.0 s | off | 0.040 | 18.4 s | 16.6 s | 42.0 s |
| 4.0 s | 1.0 s | off | 0.232 | 24.1 s | 22.7 s | 55.0 s |
| 3.0 s | 0.75 s | off | 0.202 | 33.1 s | 30.3 s | 54.0 s |
| 2.0 s | 0.5 s | off | 0.182 | 49.3 s | 47.5 s | 55.5 s |
| 4.0 s | 0.0 s | on | 0.040 | 19.9 s | 18.5 s | 42.0 s |
| 6.0 s | 0.0 s | on | 0.091 | 15.8 s | 14.4 s | 42.0 s |

Conclusions:

- Overlap makes the tiny model repeat and rewrite text at boundaries and is much
  worse here, so the default stays 4 s with no overlap.
- Smaller chunks are worse and slower; 6 s chunks lose some words.
- The context prompt changes wording slightly but does not reduce WER on this
  sample, so `VOXCRIBE_TRANSCRIPTION__CONTEXT_PROMPT` stays `false` by default.
- On this machine, `tiny` runs about 2.3 times faster than real time, so a 4 s
  chunk costs about 1.5-1.7 s of inference. The first chunk is slower because it
  loads the model.

These numbers come from one synthetic English sample. They show the direction of
each setting; they are not a general accuracy claim.
