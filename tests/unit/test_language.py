import pytest

from voxcribe.transcription.language import (
    LanguageTracker,
    script_evidence,
    text_language_hint,
)


def test_configured_language_always_wins():
    tracker = LanguageTracker("fa")

    assert tracker.observe("en", 0.99, 5.0) == "fa"
    assert tracker.observe("de", 0.2, 0.2) == "fa"
    assert tracker.current == "fa"
    assert tracker.confidence == 1.0


def test_first_reliable_detection_locks_the_language():
    tracker = LanguageTracker()

    assert tracker.current == "unknown"
    assert not tracker.is_certain
    assert tracker.observe("fa", 0.9, 4.0) == "fa"
    assert tracker.current == "fa"
    assert tracker.is_certain
    assert tracker.confidence == pytest.approx(0.9)


def test_short_or_unreliable_chunks_do_not_lock():
    tracker = LanguageTracker(min_probability=0.6, min_chunk_seconds=1.0)

    assert tracker.observe("fa", 0.4, 4.0) == "unknown"
    assert tracker.current == "unknown"
    assert tracker.confidence == 0.0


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
    assert tracker.confidence == 0.0


def test_invalid_confirmation_count_is_rejected():
    with pytest.raises(ValueError):
        LanguageTracker(switch_confirmations=0)


def test_script_evidence_maps_persian_and_english():
    assert text_language_hint("hello world") == "en"
    assert text_language_hint("سلام دنیا") == "fa"
    assert script_evidence("سلام دنیا") == ("fa", pytest.approx(1.0))


def test_script_evidence_needs_enough_letters():
    assert script_evidence("123 !!!") is None
    assert text_language_hint("ab") is None


def test_unsupported_detection_uses_script_evidence():
    tracker = LanguageTracker(switch_confirmations=2)

    assert tracker.observe("vi", 0.62, 4.0, text="سلام دنیا") == "fa"
    assert tracker.script_fallbacks == 1
    assert tracker.confidence == pytest.approx(1.0)


def test_script_fallback_respects_minimum_audio():
    tracker = LanguageTracker(min_chunk_seconds=1.0)

    assert tracker.observe("ja", 0.37, 0.5, text="سلام دنیا") == "unknown"


def test_mixed_text_is_decided_by_the_majority_script():
    tracker = LanguageTracker()
    tracker.observe("en", 0.9, 4.0)

    assert tracker.observe("de", 0.5, 4.0, text="hello world from the desktop") == "en"
    assert tracker.observe("de", 0.5, 4.0, text="یک جمله فارسی کامل") == "en"
    assert tracker.observe("de", 0.5, 4.0, text="یک جمله فارسی کامل") == "fa"


def test_unclear_script_share_gives_no_hint():
    assert text_language_hint("hello سلام") is None
    tracker = LanguageTracker()

    assert tracker.observe("vi", 0.9, 4.0, text="hello سلام") == "unknown"
    assert tracker.script_fallbacks == 0


def test_reliable_audio_detection_beats_the_script_hint():
    tracker = LanguageTracker(switch_confirmations=1)
    tracker.observe("fa", 0.9, 4.0)

    # A supported, confident audio detection wins over the script of the text.
    assert tracker.observe("en", 0.9, 4.0, text="سلام دنیا") == "en"
    assert tracker.switches == 1
