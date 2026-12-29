"""Command line entry point for development checks."""

from __future__ import annotations

import argparse
import logging
import sys

from voxcribe.audio.capture import AudioError, list_input_devices
from voxcribe.config.logging import configure_logging
from voxcribe.config.settings import Settings, load_settings
from voxcribe.core.audio_io import read_wav
from voxcribe.core.harness import TranscriptionHarness
from voxcribe.core.session import SessionStateError
from voxcribe.transcription.engine import FasterWhisperEngine, TranscriptionError

logger = logging.getLogger("voxcribe.cli")


def _force_utf8_streams() -> None:
    """Make console output UTF-8 so Persian text never raises an encode error.

    Windows consoles and redirected pipes can default to a legacy code page
    (cp1256, cp437, ...) that cannot encode Persian letters. ``errors=\"replace\"``
    keeps output safe even when a stream cannot be reconfigured.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            continue


def _add_common_options(parser: argparse.ArgumentParser, *, after_command: bool) -> None:
    """Add shared options.

    Options after the sub-command use ``SUPPRESS`` defaults so that they do not
    overwrite values given before the sub-command.
    """
    default = argparse.SUPPRESS if after_command else None
    parser.add_argument(
        "--model", default=default, help="Whisper model size or path (overrides configuration)."
    )
    parser.add_argument("--device", default=default, help="Inference device: cpu or cuda.")
    parser.add_argument(
        "--language",
        default=default,
        choices=["fa", "en", "auto"],
        help="Spoken language. Default: automatic detection.",
    )
    parser.add_argument(
        "--log-level", default=default, help="DEBUG, INFO, WARNING, ERROR or CRITICAL."
    )
    parser.add_argument(
        "--json-logs",
        action="store_true",
        default=default,
        help="Write logs as JSON lines.",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="voxcribe", description="Local speech-to-text.")
    _add_common_options(parser, after_command=False)

    subparsers = parser.add_subparsers(dest="command", required=True)

    transcribe = subparsers.add_parser("transcribe", help="Transcribe a PCM WAV file.")
    transcribe.add_argument("path", help="Path to a WAV file.")
    _add_common_options(transcribe, after_command=True)

    microphone = subparsers.add_parser("mic", help="Transcribe live microphone audio.")
    microphone.add_argument("--seconds", type=float, help="Stop automatically after N seconds.")
    _add_common_options(microphone, after_command=True)

    gui = subparsers.add_parser("gui", help="Open the desktop window.")
    _add_common_options(gui, after_command=True)

    subparsers.add_parser("devices", help="List input devices.")
    return parser


def _apply_overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    if getattr(args, "model", None):
        settings.transcription.model_size = args.model
    if getattr(args, "device", None):
        settings.transcription.device = args.device
    if getattr(args, "language", None):
        settings.transcription.language = None if args.language == "auto" else args.language
    if getattr(args, "log_level", None):
        settings.logging.level = args.log_level.upper()
    if getattr(args, "json_logs", False):
        settings.logging.format = "json"
    return settings


def _language_override(settings: Settings) -> str | None:
    return settings.transcription.language


def main(argv: list[str] | None = None) -> int:
    _force_utf8_streams()
    args = _build_parser().parse_args(argv)
    settings = _apply_overrides(load_settings(), args)
    configure_logging(settings.logging)

    if args.command == "devices":
        try:
            devices = list_input_devices()
        except AudioError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if not devices:
            print("No input devices found.")
            return 0
        for device in devices:
            print(f"{device.index}: {device.name} ({device.max_input_channels} ch)")
        return 0

    if args.command == "gui":
        from voxcribe.gui.app import run_gui

        return run_gui(settings)

    engine = FasterWhisperEngine(settings.transcription)
    harness = TranscriptionHarness(settings, engine)
    language = _language_override(settings)

    try:
        if args.command == "transcribe":
            audio, sample_rate = read_wav(args.path)
            updates = harness.transcribe_samples(audio, sample_rate, language)
            for update in updates:
                if update.text:
                    print(f"[{update.language}] {update.text}")
            return 0

        if args.command == "mic":
            harness.run(seconds=args.seconds)
            return 0
    except (
        AudioError,
        TranscriptionError,
        SessionStateError,
        FileNotFoundError,
        ValueError,
    ) as exc:
        logger.error("%s", exc)
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
