"""Thread-safe audio buffering and chunking.

Audio capture pushes small blocks and never waits for recognition. The chunker
accumulates blocks and publishes fixed-size chunks through a bounded queue. When
the consumer falls behind, the oldest queued chunk is dropped so that capture
stays real-time instead of blocking.
"""

from __future__ import annotations

import contextlib
import logging
import queue
import threading
from collections.abc import Iterable

import numpy as np

logger = logging.getLogger(__name__)

_CLOSED = object()


class AudioChunker:
    """Accumulate audio blocks and expose fixed-size chunks.

    Parameters
    ----------
    sample_rate:
        Sample rate of the incoming audio, in Hz.
    chunk_seconds:
        Target duration of each chunk.
    overlap_seconds:
        Audio repeated at the start of the next chunk. Zero disables overlap.
    max_pending_chunks:
        Queue size before the oldest chunk is thrown away.
    """

    def __init__(
        self,
        sample_rate: int,
        chunk_seconds: float = 4.0,
        overlap_seconds: float = 0.0,
        max_pending_chunks: int = 8,
    ) -> None:
        if sample_rate <= 0:
            raise ValueError("sample_rate must be positive")
        self._chunk_size = max(1, round(sample_rate * chunk_seconds))
        self._overlap = max(0, round(sample_rate * overlap_seconds))
        if self._overlap >= self._chunk_size:
            raise ValueError("overlap must be smaller than the chunk duration")

        self._queue: queue.Queue[np.ndarray | object] = queue.Queue(maxsize=max_pending_chunks)
        self._buffer = np.empty(0, dtype=np.float32)
        self._lock = threading.Lock()
        self._closed = False
        self._dropped_chunks = 0

    @property
    def chunk_size(self) -> int:
        """Frames per chunk."""
        return self._chunk_size

    @property
    def dropped_chunks(self) -> int:
        """Number of chunks dropped because the consumer was too slow."""
        return self._dropped_chunks

    @property
    def pending_chunks(self) -> int:
        """Number of chunks waiting to be consumed."""
        return self._queue.qsize()

    @property
    def buffered_samples(self) -> int:
        """Frames accumulated but not yet published as a chunk."""
        with self._lock:
            return int(self._buffer.size)

    def push(self, samples: Iterable[float] | np.ndarray) -> None:
        """Add audio. Never blocks and never raises on queue pressure."""
        block = np.asarray(samples, dtype=np.float32)
        if block.ndim > 1:
            block = block.reshape(-1)
        if block.size == 0:
            return

        with self._lock:
            if self._closed:
                logger.debug("push ignored after close")
                return
            self._buffer = np.concatenate((self._buffer, block))
            while self._buffer.size >= self._chunk_size:
                chunk = self._buffer[: self._chunk_size].copy()
                start = self._chunk_size - self._overlap
                self._buffer = self._buffer[start:]
                self._publish(chunk)

    def get(self, timeout: float | None = None) -> np.ndarray | None:
        """Return the next chunk, or ``None`` on timeout or after close."""
        try:
            item = self._queue.get(block=timeout is not None, timeout=timeout)
        except queue.Empty:
            return None
        if item is _CLOSED:
            self._requeue_closed_marker()
            return None
        return item  # type: ignore[return-value]

    def drain(self) -> list[np.ndarray]:
        """Return every queued chunk without waiting."""
        chunks: list[np.ndarray] = []
        while True:
            chunk = self.get(timeout=0)
            if chunk is None:
                return chunks
            chunks.append(chunk)

    def flush(self) -> np.ndarray | None:
        """Return the remaining partial chunk, if it holds any audio."""
        with self._lock:
            if self._buffer.size == 0:
                return None
            tail = self._buffer.copy()
            self._buffer = np.empty(0, dtype=np.float32)
        return tail

    def close(self) -> None:
        """Stop accepting audio and wake waiting consumers."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._requeue_closed_marker(force=True)

    def reset(self) -> None:
        """Drop buffered and queued audio, then accept audio again."""
        with self._lock:
            self._buffer = np.empty(0, dtype=np.float32)
            self._closed = False
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def _publish(self, chunk: np.ndarray) -> None:
        while True:
            try:
                self._queue.put_nowait(chunk)
                return
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    continue
                self._dropped_chunks += 1
                logger.warning(
                    "audio chunk queue full; dropped one chunk (total dropped=%s)",
                    self._dropped_chunks,
                )

    def _requeue_closed_marker(self, force: bool = False) -> None:
        try:
            self._queue.put_nowait(_CLOSED)
        except queue.Full:
            if force:
                with contextlib.suppress(queue.Empty):
                    self._queue.get_nowait()
                try:
                    self._queue.put_nowait(_CLOSED)
                except queue.Full:  # pragma: no cover - defensive
                    logger.debug("could not publish close marker")
