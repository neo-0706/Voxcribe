import threading

import numpy as np
import pytest

from voxcribe.audio.buffer import AudioChunker
from voxcribe.config.settings import AudioSettings, Settings
from voxcribe.core.events import (
    EventBus,
    RecognitionError,
    RecognitionStarted,
    SessionError,
    TranscriptUpdate,
)
from voxcribe.core.transcript import TranscriptManager
from voxcribe.core.worker import RecognitionWorker
from voxcribe.transcription.engine import ModelLoadError, TranscriptionResult
from voxcribe.transcription.language import LanguageTracker

SAMPLE_RATE = 8000


class FakeEngine:
    def __init__(self, results=None, error=None, load_error=None):
        self._results = list(results or [])
        self._error = error
        self._load_error = load_error
        self.load_calls = 0
        self.calls = 0
        self.prompts: list[str | None] = []

    def load(self):
        self.load_calls += 1
        if self._load_error is not None:
            raise self._load_error

    def transcribe(self, audio, sample_rate, language=None, prompt=None):
        self.prompts.append(prompt)
        index = self.calls
        self.calls += 1
        if self._error is not None:
            raise self._error
        if index < len(self._results):
            return self._results[index]
        return TranscriptionResult(text=f"chunk {index}", language="en", language_probability=0.9)


def settings(transcription=None, **audio):
    return Settings(
        audio=AudioSettings(**{"sample_rate": SAMPLE_RATE, "chunk_seconds": 1.0, **audio}),
        transcription=transcription or {"model_size": "tiny"},
    )


def make_worker(engine, chunker=None, tracker=None, on_fatal=None, settings_obj=None):
    chunker = chunker or AudioChunker(sample_rate=SAMPLE_RATE, chunk_seconds=1.0)
    bus = EventBus()
    events: list[object] = []
    bus.subscribe(events.append)
    transcript = TranscriptManager()
    worker = RecognitionWorker(
        session_id=7,
        chunker=chunker,
        engine=engine,
        bus=bus,
        settings=settings_obj or settings(),
        transcript=transcript,
        language_tracker=tracker or LanguageTracker(),
        sample_rate=SAMPLE_RATE,
        on_fatal=on_fatal,
        poll_seconds=0.01,
    )
    return worker, chunker, transcript, events


def push_chunks(chunker, count=3):
    for _ in range(count):
        chunker.push(np.full(SAMPLE_RATE, 0.1, dtype=np.float32))


def test_worker_loads_model_once_and_processes_chunks_in_order():
    engine = FakeEngine()
    worker, chunker, transcript, events = make_worker(engine)
    push_chunks(chunker, 3)
    chunker.close()

    worker.start()
    assert worker.join(5)

    started = [e for e in events if isinstance(e, RecognitionStarted)]
    updates = [e for e in events if isinstance(e, TranscriptUpdate)]
    assert engine.load_calls == 1
    assert [event.sequence for event in started] == [0, 1, 2]
    assert [event.text for event in updates] == ["chunk 0", "chunk 1", "chunk 2"]
    assert transcript.text == "chunk 0 chunk 1 chunk 2"
    assert worker.chunks_processed == 3
    assert worker.chunks_failed == 0


def test_chunk_failure_is_reported_and_processing_continues():
    engine = FakeEngine(results=[TranscriptionResult(text="first", language="en")])
    engine._error = RuntimeError("model crashed")  # every call fails
    worker, chunker, _, events = make_worker(engine)
    push_chunks(chunker, 2)
    chunker.close()

    worker.start()
    assert worker.join(5)

    errors = [e for e in events if isinstance(e, RecognitionError)]
    assert len(errors) == 2
    assert errors[0].error_type == "RuntimeError"
    assert worker.chunks_failed == 2


def test_failed_chunk_does_not_stop_later_chunks():
    class FlakyEngine(FakeEngine):
        def transcribe(self, audio, sample_rate, language=None, prompt=None):
            index = self.calls
            super().transcribe(audio, sample_rate, language)
            if index == 1:
                raise RuntimeError("boom")
            return TranscriptionResult(
                text=f"chunk {index}", language="en", language_probability=0.9
            )

    engine = FlakyEngine()
    worker, chunker, transcript, events = make_worker(engine)
    push_chunks(chunker, 3)
    chunker.close()

    worker.start()
    assert worker.join(5)

    texts = [e.text for e in events if isinstance(e, TranscriptUpdate)]
    assert texts == ["chunk 0", "chunk 2"]
    assert transcript.text == "chunk 0 chunk 2"


def test_empty_recognition_produces_no_update():
    engine = FakeEngine(results=[TranscriptionResult(text="", language="en")])
    worker, chunker, transcript, events = make_worker(engine)
    push_chunks(chunker, 1)
    chunker.close()

    worker.start()
    assert worker.join(5)

    assert transcript.text == ""
    assert not any(isinstance(e, TranscriptUpdate) for e in events)


def test_boundary_duplicate_is_not_added_twice():
    duplicate = TranscriptionResult(text="hello world", language="en", language_probability=0.9)
    engine = FakeEngine(results=[duplicate, duplicate])
    worker, chunker, transcript, events = make_worker(engine)
    push_chunks(chunker, 2)
    chunker.close()

    worker.start()
    assert worker.join(5)

    assert transcript.text == "hello world"
    assert len([e for e in events if isinstance(e, TranscriptUpdate)]) == 1


def test_language_metadata_is_stabilized():
    results = [
        TranscriptionResult(text="hello", language="en", language_probability=0.9),
        TranscriptionResult(text="salam", language="fa", language_probability=0.9),
        TranscriptionResult(text="donya", language="fa", language_probability=0.9),
    ]
    worker, chunker, _, events = make_worker(FakeEngine(results=results))
    push_chunks(chunker, 3)
    chunker.close()

    worker.start()
    assert worker.join(5)

    updates = [e for e in events if isinstance(e, TranscriptUpdate)]
    assert [update.language for update in updates] == ["en", "en", "fa"]
    assert [update.detected_language for update in updates] == ["en", "fa", "fa"]
    assert updates[2].language_probability == 0.9


def test_model_load_failure_reports_fatal_error():
    engine = FakeEngine(load_error=ModelLoadError("cannot load"))
    fatal: list[BaseException] = []
    done = threading.Event()

    def on_fatal(exc):
        fatal.append(exc)
        done.set()

    worker, chunker, _, events = make_worker(engine, on_fatal=on_fatal)
    push_chunks(chunker, 1)
    chunker.close()

    worker.start()
    assert worker.join(5)
    assert done.is_set()

    errors = [e for e in events if isinstance(e, SessionError)]
    assert len(errors) == 1
    assert errors[0].error_type == "ModelLoadError"
    assert isinstance(fatal[0], ModelLoadError)
    assert worker.chunks_processed == 0
    assert not worker.is_alive()


def test_worker_stops_when_chunker_closes_without_audio():
    worker, chunker, _, _ = make_worker(FakeEngine())
    chunker.close()

    worker.start()
    assert worker.join(5)
    assert not worker.is_alive()


def test_discarded_queue_is_not_processed():
    chunker = AudioChunker(sample_rate=SAMPLE_RATE, chunk_seconds=1.0, max_pending_chunks=10)
    push_chunks(chunker, 3)
    chunker.close(discard_pending=True)

    worker, _, _, events = make_worker(FakeEngine(), chunker=chunker)
    worker.start()
    assert worker.join(5)
    assert not any(isinstance(e, TranscriptUpdate) for e in events)


def test_aborted_worker_does_not_process_queued_chunks():
    engine = FakeEngine()
    worker, chunker, _, events = make_worker(engine)
    push_chunks(chunker, 3)
    chunker.close()
    worker.request_abort()

    worker.start()
    assert worker.join(5)

    assert worker.chunks_processed == 0
    assert not any(isinstance(e, TranscriptUpdate) for e in events)


def test_context_prompt_carries_the_previous_transcript():
    engine = FakeEngine()
    worker, chunker, _, _ = make_worker(
        engine, settings_obj=settings(transcription={"model_size": "tiny", "context_prompt": True})
    )
    push_chunks(chunker, 2)
    chunker.close()

    worker.start()
    assert worker.join(5)

    assert engine.prompts[0] is None
    assert engine.prompts[1] == "chunk 0"


def test_context_prompt_can_be_disabled():
    engine = FakeEngine()
    worker, chunker, _, _ = make_worker(
        engine,
        settings_obj=settings(transcription={"model_size": "tiny", "context_prompt": False}),
    )
    push_chunks(chunker, 2)
    chunker.close()

    worker.start()
    assert worker.join(5)

    assert engine.prompts == [None, None]


def test_silent_chunks_are_skipped_without_inference():
    engine = FakeEngine()
    chunker = AudioChunker(sample_rate=SAMPLE_RATE, chunk_seconds=1.0)
    chunker.push(np.zeros(SAMPLE_RATE, dtype=np.float32))
    push_chunks(chunker, 1)
    chunker.close()

    worker, _, transcript, events = make_worker(engine, chunker=chunker)
    worker.start()
    assert worker.join(5)

    assert worker.chunks_silent == 1
    assert engine.calls == 1
    assert worker.chunks_processed == 1
    assert transcript.text == "chunk 0"
    assert [event.sequence for event in events if isinstance(event, RecognitionStarted)] == [0]


def test_updates_report_queue_depth_and_backlog():
    chunker = AudioChunker(sample_rate=SAMPLE_RATE, chunk_seconds=1.0, max_pending_chunks=8)
    push_chunks(chunker, 4)
    chunker.close()

    worker, _, _, events = make_worker(FakeEngine(), chunker=chunker)
    worker.start()
    assert worker.join(5)

    updates = [event for event in events if isinstance(event, TranscriptUpdate)]
    assert updates[0].queue_depth == 3
    assert updates[0].backlog_seconds == pytest.approx(3.0)
    assert updates[0].language_certain is True


def test_dropped_chunks_are_reported_in_updates():
    chunker = AudioChunker(sample_rate=SAMPLE_RATE, chunk_seconds=1.0, max_pending_chunks=1)
    push_chunks(chunker, 3)
    chunker.close()

    worker, _, _, events = make_worker(FakeEngine(), chunker=chunker)
    worker.start()
    assert worker.join(5)

    update = next(e for e in events if isinstance(e, TranscriptUpdate))
    assert update.dropped_chunks == 2
