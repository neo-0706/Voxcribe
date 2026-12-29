import io
import sys

from voxcribe.cli import _force_utf8_streams


def test_persian_output_works_with_a_legacy_console_code_page(monkeypatch):
    raw = io.BytesIO()
    legacy = io.TextIOWrapper(raw, encoding="cp1256", errors="strict")
    monkeypatch.setattr(sys, "stdout", legacy)
    monkeypatch.setattr(sys, "stderr", io.StringIO())

    _force_utf8_streams()
    print("سلام دنیا")
    legacy.flush()

    assert raw.getvalue().decode("utf-8").strip() == "سلام دنیا"


def test_streams_without_reconfigure_are_ignored(monkeypatch):
    class Plain:
        def __init__(self):
            self.written = []

        def write(self, text):
            self.written.append(text)

    plain = Plain()
    monkeypatch.setattr(sys, "stdout", plain)
    monkeypatch.setattr(sys, "stderr", plain)

    _force_utf8_streams()

    assert plain.written == []
