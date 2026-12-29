import pytest

from voxcribe.transcription.language import LanguageTracker


def test_configured_language_always_wins():
    tracker = LanguageTracker("fa")

    assert tracker.observe("en", 0.99, 5.0) == "fa"
    assert tracker.observe("de", 0.2, 0.2) == "fa"
    assert tracker.current == "fa"


def test_first_reliable_detection_locks_the_language():
    tracker = LanguageTracker()

    assert tracker.current == "unknown"
    assert tracker.observe("fa", 0.9, 4.0) == "fa"
    assert tracker.current == "fa"


def test_short_or_unreliable_chunks_do_not_lock():
    tracker = LanguageTracker(min_probability=0.6, min_chunk_seconds=1.0)

    assert tracker.observe("fa", 0.4, 4.0) == "fa"
    assert tracker.current == "unknown"


def test_unsupported_language_is_ignored():
    tracker = LanguageTracker()
    tracker.observe("fa", 0.9, 4.0)

    assert tracker.observe("vi", 0.99, 4.0) == "fa"
    assert tracker.observe("de", 0.99, 0.5) == "fa"


def test_language_switch_needs_confirmations():
    tracker = LanguageTracker(switch_confirmations=2)
    tracker.observe("en", 0.9, 4.0)

    assert tracker.observe("fa", 0.9, 4.0) == "en"
    assert tracker.switches == 0
    assert tracker.observe("fa", 0.9, 4.0) == "fa"
    assert tracker.switches == 1


def test_agreeing_old_language_resets_a_pending_switch():
    tracker = LanguageTracker(switch_confirmations=2)
    tracker.observe("en", 0.9, 4.0)

    tracker.observe("fa", 0.9, 4.0)
    assert tracker.observe("en", 0.9, 4.0) == "en"
    assert tracker.observe("fa", 0.9, 4.0) == "en"


def test_weak_disagreement_does_not_count_towards_a_switch():
    tracker = LanguageTracker(switch_confirmations=2, min_probability=0.8)
    tracker.observe("en", 0.9, 4.0)

    assert tracker.observe("fa", 0.5, 4.0) == "en"
    assert tracker.observe("fa", 0.9, 4.0) == "en"
    assert tracker.observe("fa", 0.9, 4.0) == "fa"


def test_reset_restores_configured_state():
    tracker = LanguageTracker()
    tracker.observe("fa", 0.9, 4.0)
    tracker.reset()

    assert tracker.current == "unknown"
    assert tracker.switches == 0


def test_invalid_confirmation_count_is_rejected():
    with pytest.raises(ValueError):
        LanguageTracker(switch_confirmations=0)
