"""Central application settings.

Settings are read from environment variables with the ``VOXCRIBE_`` prefix.
Nested values use a double underscore, for example
``VOXCRIBE_TRANSCRIPTION__MODEL_SIZE=small``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LanguageCode = Literal["fa", "en"]
LANGUAGE_CHOICES: tuple[str, ...] = ("fa", "en")


class AudioSettings(BaseModel):
    """Microphone capture and chunking configuration."""

    sample_rate: int = Field(default=16_000, ge=8_000, le=96_000)
    channels: int = Field(default=1, ge=1, le=8)
    block_seconds: float = Field(
        default=0.1, gt=0, le=1.0, description="Duration of each audio callback block."
    )
    chunk_seconds: float = Field(
        default=4.0, gt=0.5, le=30.0, description="Duration of each recognition chunk."
    )
    overlap_seconds: float = Field(
        default=0.0, ge=0.0, le=5.0, description="Audio kept from the previous chunk."
    )
    max_pending_chunks: int = Field(
        default=8, ge=1, le=128, description="Chunks queued before old audio is dropped."
    )
    device: str | None = Field(default=None, description="Input device name or index.")

    @property
    def block_size(self) -> int:
        """Frames per audio callback block."""
        return max(1, round(self.sample_rate * self.block_seconds))

    @property
    def chunk_size(self) -> int:
        """Frames per recognition chunk."""
        return max(1, round(self.sample_rate * self.chunk_seconds))

    @property
    def overlap_size(self) -> int:
        """Frames of overlap carried into the next chunk."""
        return max(0, round(self.sample_rate * self.overlap_seconds))

    def model_post_init(self, __context: object) -> None:
        if self.overlap_size >= self.chunk_size:
            raise ValueError("audio.overlap_seconds must be smaller than chunk_seconds")


class TranscriptionSettings(BaseModel):
    """Faster-Whisper configuration."""

    model_size: str = Field(
        default="small",
        description="Whisper model name or local path, for example tiny, base, small, medium.",
    )
    device: str = Field(default="cpu", description="Inference device: cpu or cuda.")
    compute_type: str = Field(default="int8", description="CTranslate2 compute type.")
    language: str | None = Field(
        default=None,
        description="Language code (fa, en) or None for automatic detection.",
    )
    beam_size: int = Field(default=5, ge=1, le=10)
    download_root: str | None = Field(
        default=None, description="Directory that caches downloaded models."
    )
    language_min_probability: float = Field(
        default=0.6,
        ge=0.0,
        le=1.0,
        description="Minimum detection confidence before a chunk can change the language.",
    )
    language_min_chunk_seconds: float = Field(
        default=1.0,
        ge=0.0,
        le=30.0,
        description="Minimum chunk audio before a chunk can change the language.",
    )
    language_switch_confirmations: int = Field(
        default=2,
        ge=1,
        le=10,
        description="Reliable chunks that must agree before the reported language changes.",
    )
    context_prompt: bool = Field(
        default=False,
        description=(
            "Give the model the tail of the transcript as a prompt for the next chunk. "
            "Off by default: the measured sample showed no gain."
        ),
    )
    context_prompt_chars: int = Field(
        default=200,
        ge=0,
        le=2000,
        description="Maximum characters of earlier transcript used as the chunk prompt.",
    )
    silence_rms_threshold: float = Field(
        default=0.0005,
        gt=0.0,
        le=0.1,
        description="Chunks quieter than this RMS value are skipped without inference.",
    )

    @field_validator("language")
    @classmethod
    def _validate_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if normalized not in LANGUAGE_CHOICES:
            raise ValueError(
                f"language must be one of {LANGUAGE_CHOICES} or unset for auto detection"
            )
        return normalized


class LoggingSettings(BaseModel):
    """Logging configuration."""

    level: str = Field(default="INFO")
    format: Literal["text", "json"] = "text"
    file: str | None = Field(
        default=None,
        description="Log file path. The desktop window writes one when packaged.",
    )

    @field_validator("level")
    @classmethod
    def _validate_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.strip().upper()
        if normalized not in allowed:
            raise ValueError(f"log level must be one of {sorted(allowed)}")
        return normalized


class Settings(BaseSettings):
    """Root settings object shared by every layer."""

    model_config = SettingsConfigDict(
        env_prefix="VOXCRIBE_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    audio: AudioSettings = Field(default_factory=AudioSettings)
    transcription: TranscriptionSettings = Field(default_factory=TranscriptionSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    stop_timeout_seconds: float = Field(
        default=30.0,
        ge=1.0,
        le=300.0,
        description=(
            "How long stopping waits for the chunk in progress. Larger models need more time; "
            "audio still queued after this limit is not transcribed."
        ),
    )


def load_settings() -> Settings:
    """Load settings from the environment and optional ``.env`` file."""
    return Settings()
