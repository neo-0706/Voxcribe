from voxcribe.core.events import (
    EventBus,
    RecognitionError,
    SessionState,
    SessionStateChanged,
)


def test_events_reach_every_subscriber_in_order():
    bus = EventBus()
    first: list[object] = []
    second: list[object] = []
    unsubscribe = bus.subscribe(first.append)
    bus.subscribe(second.append)

    event = SessionStateChanged(1, SessionState.RUNNING)
    bus.emit(event)
    unsubscribe()
    bus.emit(RecognitionError(1, 0, "ValueError", "boom"))

    assert first == [event]
    assert len(second) == 2


def test_listener_failure_does_not_block_other_listeners():
    bus = EventBus()
    received: list[object] = []
    bus.subscribe(lambda event: 1 / 0)
    bus.subscribe(received.append)

    bus.emit(SessionStateChanged(1, SessionState.STARTING))

    assert len(received) == 1


def test_unsubscribe_is_idempotent():
    bus = EventBus()
    received: list[object] = []
    unsubscribe = bus.subscribe(received.append)

    unsubscribe()
    unsubscribe()
    bus.emit(SessionStateChanged(1, SessionState.RUNNING))

    assert received == []
