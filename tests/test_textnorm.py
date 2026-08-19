from hookline.textnorm import (
    canonicalize_article_text,
    prepare_article_body,
    split_into_segments,
    strip_html,
)


def test_strip_html_paragraph_breaks():
    raw = "<p>First para.</p><p>Second para.</p>"
    assert strip_html(raw) == "First para.\n\nSecond para.\n\n"


def test_strip_html_br_and_entities():
    raw = "Line one<br>Line two &amp; more"
    assert strip_html(raw) == "Line one\n\nLine two & more"


def test_canonicalize_collapses_nbsp_and_softhyphen():
    raw = "Hello\xa0world­today"
    out = canonicalize_article_text(raw)
    # nbsp -> space; soft hyphen is a hyphenation point (invisible, no space
    # of its own) so it is stripped to nothing, not replaced with a space.
    assert out == "Hello worldtoday"


def test_canonicalize_normalizes_crlf():
    raw = "para one\r\n\r\npara two"
    out = canonicalize_article_text(raw)
    assert out == "para one\n\npara two"


def test_canonicalize_collapses_midsentence_wrap_to_space():
    raw = "This sentence\nwraps mid-line.\n\nThis is a new paragraph."
    out = canonicalize_article_text(raw)
    assert out == "This sentence wraps mid-line.\n\nThis is a new paragraph."


def test_canonicalize_collapses_triple_newline_to_double():
    raw = "para one\n\n\n\npara two"
    out = canonicalize_article_text(raw)
    assert out == "para one\n\npara two"


def test_split_into_segments_drops_blank_entries():
    canonical = "seg one\n\nseg two\n\n\n\nseg three"
    # triple+ newlines are already collapsed by canonicalize before this is
    # called in practice, but split_into_segments must be robust on its own.
    segs = split_into_segments(canonical.replace("\n\n\n\n", "\n\n\n\n"))
    assert "seg one" in segs
    assert "seg two" in segs
    assert "seg three" in segs
    assert all(s.strip() for s in segs)


def test_prepare_article_body_end_to_end():
    raw_html = "<p>Alpha claim with detail.</p><p>Beta claim, second graf.</p>"
    canonical, segments = prepare_article_body(raw_html)
    assert segments == ["Alpha claim with detail.", "Beta claim, second graf."]
    # segments must be exactly canonical_text.split("\n\n") (blank-stripped) —
    # the invariant the citation resolver depends on.
    assert segments == [s for s in canonical.split("\n\n") if s.strip()]


def test_zero_width_characters_stripped():
    raw = "word​with‌zero‍width"
    out = canonicalize_article_text(raw)
    assert "​" not in out
    assert "‌" not in out
    assert "‍" not in out
