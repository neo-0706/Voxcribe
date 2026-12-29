import threading
import time

import numpy as np
import pytest

from voxcribe.audio.buffer import AudioChunker


def blocks(total_frames, block_frames, value=0.1):
    remaining = total_frames
    while remaining > 0:
        size = min(block_frames, remaining)
        remaining -= size
        yield np.full(size, value, dtype=np.float32)


def test_emits_chunk_only_when_full():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0)
    chunker.push(np.zeros(600, dtype=np.float32))
    assert chunker.get(timeout=0) is None
    assert chunker.buffered_samples == 600

    chunker.push(np.ones(400, dtype=np.float32))
    chunk = chunker.get(timeout=0)
    assert chunk is not None
    assert chunk.size == 1000
    assert chunker.buffered_samples == 0


def test_partial_audio_comes_from_flush():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0)
    chunker.push(np.zeros(250, dtype=np.float32))
    tail = chunker.flush()
    assert tail is not None
    assert tail.size == 250
    assert chunker.flush() is None


def test_overlap_repeats_audio_in_next_chunk():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0, overlap_seconds=0.2)
    chunker.push(np.arange(1000, dtype=np.float32))
    first = chunker.get(timeout=0)
    assert first is not None
    assert chunker.buffered_samples == 200

    chunker.push(np.arange(1000, 1800, dtype=np.float32))
    second = chunker.get(timeout=0)
    assert second is not None
    np.testing.assert_array_equal(second[:200], first[-200:])
    np.testing.assert_array_equal(second[200:], np.arange(1000, 1800, dtype=np.float32))


def test_queue_pressure_drops_oldest_chunk_instead_of_blocking():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0, max_pending_chunks=1)
    started = time.perf_counter()
    for index in range(5):
        chunker.push(np.full(1000, index, dtype=np.float32))
    elapsed = time.perf_counter() - started

    assert elapsed < 1.0
    assert chunker.dropped_chunks == 4
    chunk = chunker.get(timeout=0)
    assert chunk is not None
    assert chunk[0] == pytest.approx(4.0)


def test_close_wakes_consumer_and_stays_closed():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0)
    chunker.close()

    assert chunker.get(timeout=0) is None
    assert chunker.get(timeout=0) is None

    chunker.push(np.ones(1000, dtype=np.float32))
    assert chunker.get(timeout=0) is None


def test_close_wakes_a_waiting_consumer():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0)
    result: list[np.ndarray | None] = []

    def consume():
        result.append(chunker.get(timeout=5))

    thread = threading.Thread(target=consume)
    thread.start()
    time.sleep(0.05)
    chunker.close()
    thread.join(timeout=2)

    assert result == [None]


def test_concurrent_push_and_get_lose_no_audio():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=0.1, max_pending_chunks=200)
    received: list[np.ndarray] = []

    def produce():
        for _ in range(100):
            chunker.push(np.ones(100, dtype=np.float32))

    producer = threading.Thread(target=produce)
    producer.start()
    while producer.is_alive() or chunker.pending_chunks:
        chunk = chunker.get(timeout=0.5)
        if chunk is not None:
            received.append(chunk)
    producer.join()

    assert sum(chunk.size for chunk in received) == 10_000


def test_reset_clears_state_and_allows_new_audio():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0)
    chunker.push(np.ones(500, dtype=np.float32))
    chunker.close()

    chunker.reset()
    assert chunker.buffered_samples == 0
    assert chunker.pending_chunks == 0

    chunker.push(np.ones(1000, dtype=np.float32))
    chunk = chunker.get(timeout=0)
    assert chunk is not None


def test_two_dimensional_blocks_are_accepted():
    chunker = AudioChunker(sample_rate=1000, chunk_seconds=1.0)
    chunker.push(np.ones((1000, 1), dtype=np.float32))
    chunk = chunker.get(timeout=0)
    assert chunk is not None
    assert chunk.shape == (1000,)


def test_invalid_parameters_are_rejected():
    with pytest.raises(ValueError):
        AudioChunker(sample_rate=0)
    with pytest.raises(ValueError):
        AudioChunker(sample_rate=1000, chunk_seconds=1.0, overlap_seconds=1.0)
