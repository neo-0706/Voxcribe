from voxcribe.core.transcript import TranscriptManager


def test_appends_text_and_keeps_order():
    manager = TranscriptManager()

    assert manager.append("hello", sequence=0, language="en") == "hello"
    assert manager.append("world", sequence=1, language="en") == "world"

    assert manager.text == "hello world"
    assert [segment.sequence for segment in manager.segments] == [0, 1]


def test_overlap_words_are_removed_at_the_boundary():
    manager = TranscriptManager()
    manager.append("the quick brown fox", sequence=0)

    added = manager.append("brown fox jumps over", sequence=1)

    assert added == "jumps over"
    assert manager.text == "the quick brown fox jumps over"


def test_partial_word_match_is_not_removed():
    manager = TranscriptManager()
    manager.append("the quick brown fox", sequence=0)

    added = manager.append("brownish fox jumps", sequence=1)

    assert added == "brownish fox jumps"


def test_full_duplicate_chunk_adds_nothing():
    manager = TranscriptManager()
    manager.append("hello world", sequence=0)

    added = manager.append("hello world", sequence=1)

    assert added == ""
    assert manager.text == "hello world"
    assert len(manager.segments) == 1


def test_case_and_punctuation_do_not_prevent_matching():
    manager = TranscriptManager()
    manager.append("Persian text,", sequence=0)

    added = manager.append("persian text, continues", sequence=1)

    assert added == "continues"


def test_repeated_sequence_is_ignored():
    manager = TranscriptManager()
    manager.append("first", sequence=0)

    assert manager.append("second", sequence=0) == ""
    assert manager.append("second", sequence=-1) == ""
    assert manager.text == "first"


def test_empty_text_is_ignored():
    manager = TranscriptManager()

    assert manager.append("   ", sequence=0) == ""
    assert manager.text == ""


def test_clear_resets_state():
    manager = TranscriptManager()
    manager.append("hello", sequence=0)
    manager.clear()

    assert manager.text == ""
    assert manager.segments == ()
    assert manager.last_sequence is None
    assert manager.append("again", sequence=0) == "again"


def test_listeners_get_the_full_text_and_can_fail():
    manager = TranscriptManager()
    seen: list[str] = []
    manager.subscribe(lambda text: 1 / 0)
    unsubscribe = manager.subscribe(seen.append)

    manager.append("hello", sequence=0)
    unsubscribe()
    manager.append("world", sequence=1)

    assert seen == ["hello"]
    assert manager.text == "hello world"


def test_max_overlap_words_limits_removal():
    manager = TranscriptManager(max_overlap_words=1)
    manager.append("alpha beta", sequence=0)

    added = manager.append("alpha beta gamma", sequence=1)

    # Only the last previous word may match, and it does not.
    assert added == "alpha beta gamma"
