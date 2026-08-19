import pytest

from hookline.models import PitchClaim, RejectedClaim, VerifiedClaim
from hookline.resolve import (
    citation_integrity,
    render_pitch_body,
    resolve_claim,
    resolve_claims,
)
from hookline.textnorm import prepare_article_body

RAW_HTML = (
    "<p>Segment one talks about rates.</p>"
    "<p>Segment two talks about inflation.</p>"
    "<p>Segment three talks about the outlook.</p>"
)


@pytest.fixture()
def article():
    canonical, segments = prepare_article_body(RAW_HTML)
    return canonical, segments


def test_valid_single_id_resolves(article):
    canonical, segments = article
    claim = PitchClaim(claim="Rates were discussed.", source_segment_ids=[1])
    result = resolve_claim(claim, segments, canonical)
    assert isinstance(result, VerifiedClaim)
    assert result.quote_verified is True
    assert result.verbatim_quote == segments[0]
    assert result.source_segment_ids == [1]


def test_out_of_range_id_is_rejected_not_rendered(article):
    canonical, segments = article
    claim = PitchClaim(claim="Fabricated claim.", source_segment_ids=[999])
    result = resolve_claim(claim, segments, canonical)
    assert isinstance(result, RejectedClaim)
    assert result.reason == "out_of_range"
    assert result.out_of_range_segment_ids == [999]


def test_empty_id_list_is_rejected(article):
    canonical, segments = article
    claim = PitchClaim(claim="No evidence given.", source_segment_ids=[])
    result = resolve_claim(claim, segments, canonical)
    assert isinstance(result, RejectedClaim)
    assert result.reason == "no_ids_emitted"


def test_partial_resolution_keeps_valid_ids_drops_invalid(article):
    canonical, segments = article
    claim = PitchClaim(claim="Mixed valid/invalid.", source_segment_ids=[1, 999])
    result = resolve_claim(claim, segments, canonical)
    assert isinstance(result, VerifiedClaim)
    assert result.source_segment_ids == [1]
    assert result.quote_verified is True


def test_multi_id_claim_joins_quotes_in_order(article):
    canonical, segments = article
    claim = PitchClaim(claim="Two-segment claim.", source_segment_ids=[2, 1])
    result = resolve_claim(claim, segments, canonical)
    assert isinstance(result, VerifiedClaim)
    # ids are sorted regardless of emission order
    assert result.source_segment_ids == [1, 2]
    assert result.verbatim_quote == segments[0] + "\n\n" + segments[1]


def test_char_offsets_match_canonical_text_exactly(article):
    """Property test: for every segment i, resolving [i] must produce
    char_start/char_end such that canonical_text[start:end] == segments[i-1].
    This is exactly the invariant that catches a 1-based/0-based off-by-one —
    the failure mode that would silently cite the wrong paragraph."""
    canonical, segments = article
    for i in range(1, len(segments) + 1):
        claim = PitchClaim(claim=f"claim for segment {i}", source_segment_ids=[i])
        result = resolve_claim(claim, segments, canonical)
        assert isinstance(result, VerifiedClaim)
        assert result.char_start is not None
        assert result.char_end is not None
        assert canonical[result.char_start : result.char_end] == segments[i - 1]


def test_rejected_claim_text_is_stripped_from_rendered_pitch(article):
    canonical, segments = article
    claims = [
        PitchClaim(claim="Real claim, cited.", source_segment_ids=[1]),
        PitchClaim(claim="Fabricated claim, uncited.", source_segment_ids=[999]),
    ]
    verified, rejected = resolve_claims(claims, segments, canonical)
    assert len(verified) == 1
    assert len(rejected) == 1
    body = render_pitch_body(verified)
    assert "Real claim" in body
    assert "Fabricated claim" not in body


def test_citation_integrity_all_verified():
    v = [VerifiedClaim(claim="x", source_segment_ids=[1], verbatim_quotes=["x"],
                        verbatim_quote="x", context_window="", char_start=0,
                        char_end=1, quote_verified=True)]
    assert citation_integrity(v, []) == 1.0


def test_citation_integrity_no_claims_defaults_to_one():
    assert citation_integrity([], []) == 1.0


def test_citation_integrity_mixed():
    v = [VerifiedClaim(claim="x", source_segment_ids=[1], verbatim_quotes=["x"],
                        verbatim_quote="x", context_window="", char_start=0,
                        char_end=1, quote_verified=True)]
    r = [RejectedClaim(claim="y", out_of_range_segment_ids=[9],
                        total_segments=3, reason="out_of_range")]
    assert citation_integrity(v, r) == 0.5


def test_delimiter_breakout_text_does_not_break_resolution(article):
    """A segment containing literal '<<3>>'-looking text must still resolve
    correctly by id — the resolver works on integers/indices, never by
    string-searching for a marker inside segment content."""
    canonical, segments = prepare_article_body(
        "<p>Normal segment.</p><p>Contains literal &lt;&lt;3&gt;&gt; markers in body text.</p>"
    )
    claim = PitchClaim(claim="cites the marker segment", source_segment_ids=[2])
    result = resolve_claim(claim, segments, canonical)
    assert isinstance(result, VerifiedClaim)
    assert "<<3>>" in result.verbatim_quote
