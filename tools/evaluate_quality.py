"""Measure transcription quality and timing for Voxcribe.

This tool is separate from the application and is not imported by it. It needs a
real WAV file, a reference text and (on the first run) a Whisper model download,
so it is never part of the default test suite.

Example::

    python tools/evaluate_quality.py samples/en.wav --reference samples/en.txt \
        --chunk 4.0 --overlap 0.0 --model tiny
    python tools/evaluate_quality.py samples/fa.wav --reference samples/fa.txt \
        --language fa --model small

The script prints one line per configuration: word error rate (WER) after
normalization, the number of chunks, wall time, inference time per chunk and the
last reported backlog. WER is an automated measure of words only; it says
nothing about punctuation, layout or which language a word belongs to.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from voxcribe.config.settings import Settings
from voxcribe.core.audio_io import read_wav
from voxcribe.core.harness import TranscriptionHarness
from voxcribe.transcription.engine import FasterWhisperEngine

# Persian letters that are written in several ways are folded before comparison.
_CHAR_FOLD = str.maketrans({"ي": "ی", "ك": "ک", "ۀ": "ه", "\u200c": " ", "\u200f": " "})
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    """Lowercase, fold Persian letters, drop punctuation, collapse spaces."""
    folded = text.translate(_CHAR_FOLD).casefold()
    return " ".join(_PUNCT.sub(" ", folded).split())


def words(text: str) -> list[str]:
    return normalize(text).split()


def word_error_rate(reference: str, hypothesis: str) -> float:
    """WER with word-level Levenshtein distance. Substitutions, deletions and
    insertions all count as one error."""
    ref = words(reference)
    hyp = words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    previous = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, start=1):
        current = [i]
        for j, hyp_word in enumerate(hyp, start=1):
            cost = 0 if ref_word == hyp_word else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1] / len(ref)


def resample(audio: np.ndarray, rate: int, target: int = 16_000) -> np.ndarray:
    """Linear resampling to the rate Whisper expects."""
    if rate == target:
        return audio
    duration = audio.size / rate
    target_times = np.arange(int(duration * target + 0.5)) / target
    return np.interp(target_times, np.arange(audio.size) / rate, audio).astype(np.float32)


@dataclass
class Measurement:
    chunk_seconds: float
    overlap_seconds: float
    prompt: bool
    wer: float
    chunks: int
    wall_seconds: float
    inference_seconds: float
    audio_seconds: float
    text: str


def measure(
    audio: np.ndarray,
    reference: str,
    *,
    chunk_seconds: float,
    overlap_seconds: float,
    model_size: str,
    language: str | None,
    prompt: bool,
    beam_size: int,
) -> Measurement:
    settings = Settings()
    settings.audio.chunk_seconds = chunk_seconds
    settings.audio.overlap_seconds = overlap_seconds
    settings.transcription.model_size = model_size
    settings.transcription.language = language
    settings.transcription.context_prompt = prompt
    settings.transcription.beam_size = beam_size
    engine = FasterWhisperEngine(settings.transcription)
    harness = TranscriptionHarness(settings, engine)

    started = time.perf_counter()
    updates = harness.transcribe_samples(audio)
    wall = time.perf_counter() - started
    text = " ".join(update.text for update in updates)
    return Measurement(
        chunk_seconds=chunk_seconds,
        overlap_seconds=overlap_seconds,
        prompt=prompt,
        wer=word_error_rate(reference, text),
        chunks=len(updates),
        wall_seconds=wall,
        inference_seconds=sum(update.elapsed_seconds for update in updates),
        audio_seconds=sum(update.audio_seconds for update in updates),
        text=text,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="PCM WAV file, mono or stereo.")
    parser.add_argument(
        "--reference", type=Path, required=True, help="Text file with the spoken words."
    )
    parser.add_argument("--model", default="tiny", help="Whisper model size (default: tiny).")
    parser.add_argument("--language", choices=["auto", "fa", "en"], default="auto")
    parser.add_argument("--beam-size", type=int, default=5)
    parser.add_argument(
        "--chunk",
        type=float,
        nargs="+",
        default=[4.0],
        help="One or more chunk durations in seconds (default: 4.0).",
    )
    parser.add_argument(
        "--overlap",
        type=float,
        nargs="+",
        default=[0.0],
        help="One or more overlap durations in seconds (default: 0.0).",
    )
    parser.add_argument(
        "--prompt",
        action="store_true",
        help="Use the transcript tail as context for the next chunk.",
    )
    parser.add_argument("--show-text", action="store_true", help="Print the hypothesis text.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    reference = args.reference.read_text(encoding="utf-8").strip()
    if not reference:
        print("error: the reference text is empty", file=sys.stderr)
        return 2
    audio, rate = read_wav(args.audio)
    audio = resample(audio, rate)
    language = None if args.language == "auto" else args.language
    print(
        f"audio={audio.size / 16_000:.1f}s model={args.model} language={args.language} "
        f"reference_words={len(words(reference))}"
    )
    for chunk in args.chunk:
        for overlap in args.overlap:
            try:
                result = measure(
                    audio,
                    reference,
                    chunk_seconds=chunk,
                    overlap_seconds=overlap,
                    model_size=args.model,
                    language=language,
                    prompt=args.prompt,
                    beam_size=args.beam_size,
                )
            except ValueError as exc:
                print(f"chunk={chunk} overlap={overlap}: skipped ({exc})")
                continue
            ratio = result.audio_seconds / result.wall_seconds if result.wall_seconds else 0.0
            print(
                f"chunk={result.chunk_seconds:.1f} overlap={result.overlap_seconds:.2f} "
                f"prompt={result.prompt}: wer={result.wer:.3f} chunks={result.chunks} "
                f"wall={result.wall_seconds:.1f}s infer={result.inference_seconds:.1f}s "
                f"audio={result.audio_seconds:.1f}s speed={ratio:.1f}x realtime"
            )
            if args.show_text:
                print(f"  text: {result.text}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
