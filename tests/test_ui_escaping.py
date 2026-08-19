"""UI is the last line of defense for untrusted RSS content -- everything
that reaches the rendered board (titles, urls, quotes, pitch text) came
from the open internet or an LLM grounded in it. These tests pin that
_render_card/_render_empty_state never emit unescaped attacker-controlled
HTML, independent of whether the LLM/citation layer behaved."""

from __future__ import annotations

from hookline.models import HookBoard, HookCard, RejectedClaim, VerifiedClaim
from hookline.ui import _render_board, _render_card, _safe_href

XSS_PAYLOAD = '<img src=x onerror=alert(1)>"><script>alert(2)</script>'


def _make_card(**overrides) -> HookCard:
    base = dict(
        article_id="a1",
        title="Normal title",
        url="https://example.com/article",
        relevance=80,
        angle="expert_commentary",
        rationale="fits",
        subject_line="Subject",
        pitch_body="Pitch body.",
        suggested_angle="angle",
        verified_claims=[],
        rejected_claims=[],
        citation_integrity=1.0,
    )
    base.update(overrides)
    return HookCard(**base)


def test_malicious_title_is_escaped_not_executed():
    card = _make_card(title=XSS_PAYLOAD)
    html = _render_card(card)
    assert "<script>" not in html
    assert "<img" not in html
    assert "&lt;script&gt;" in html


def test_malicious_pitch_body_is_escaped():
    card = _make_card(pitch_body=XSS_PAYLOAD)
    html = _render_card(card)
    assert "<script>" not in html
    assert "<img" not in html  # inert as escaped text; only the raw tag would execute


def test_malicious_subject_line_is_escaped():
    card = _make_card(subject_line=XSS_PAYLOAD)
    html = _render_card(card)
    assert "<script>" not in html


def test_malicious_verbatim_quote_is_escaped():
    vc = VerifiedClaim(
        claim=XSS_PAYLOAD,
        source_segment_ids=[1],
        verbatim_quotes=[XSS_PAYLOAD],
        verbatim_quote=XSS_PAYLOAD,
        context_window="",
        char_start=0,
        char_end=10,
        quote_verified=True,
    )
    card = _make_card(verified_claims=[vc])
    html = _render_card(card)
    assert "<script>" not in html
    assert "<img" not in html  # inert as escaped text; only the raw tag would execute


def test_javascript_uri_scheme_never_becomes_a_clickable_href():
    card = _make_card(url="javascript:alert(document.cookie)")
    html = _render_card(card)
    assert "javascript:" not in html
    assert "<a href=" not in html  # falls back to plain (escaped) title text


def test_https_url_still_renders_as_a_real_link():
    card = _make_card(url="https://example.com/story")
    html = _render_card(card)
    assert 'href="https://example.com/story"' in html
    assert 'rel="noopener noreferrer"' in html


def test_url_with_quote_character_cannot_break_out_of_href_attribute():
    card = _make_card(url='https://example.com/"><script>alert(3)</script>')
    html = _render_card(card)
    assert "<script>" not in html


def test_malicious_abstain_reason_is_escaped():
    board = HookBoard(
        client_id="c1",
        generated_at="now",
        articles_fetched=1,
        articles_after_dedupe=1,
        articles_scored=1,
        abstained=1,
        claims_verified=0,
        claims_rejected=0,
        cost_usd=0.0,
        cards=[],
        abstain_reason=XSS_PAYLOAD,
    )
    html = _render_board(board)
    assert "<script>" not in html


def test_safe_href_rejects_non_http_schemes():
    assert _safe_href("javascript:alert(1)") == ""
    assert _safe_href("data:text/html,<script>alert(1)</script>") == ""
    assert _safe_href("https://ok.example.com") != ""
    assert _safe_href("http://ok.example.com") != ""
