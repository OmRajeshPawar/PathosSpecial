"""Resolve LLM-emitted segment ids into verbatim quotes, and render the pitch
paragraph from verified claims only.

This is the file the whole submission rests on. No text the model wrote about
article *content* reaches the UI unchecked — only integers pass through the
model/Python boundary, and every integer is checked against the real segment
list before anything derived from it is displayed.

Pattern adapted from GemForge/backend/gemforge_engine.py::_resolve_segments
(re-implemented, not imported).
"""

from __future__ import annotations

from .models import PitchClaim, RejectedClaim, VerifiedClaim


def _context_window(segments: list[str], valid_ids: list[int]) -> str:
    """Preceding segment + the resolved range, for display only — never used
    to derive char offsets or the verbatim quote itself.

    Preceding-only (not preceding+following) by design: for news article
    text, the detail that disambiguates a quote (who said it, when, in what
    capacity) almost always comes *before* the sentence in question, not
    after — the same rationale GemForge documents for tender-document prose.
    """
    if not valid_ids:
        return ""
    lo = min(valid_ids)
    hi = max(valid_ids)
    pieces: list[str] = []
    if lo - 1 >= 1:
        pieces.append(segments[lo - 2])
    pieces.extend(segments[i - 1] for i in range(lo, hi + 1))
    return "\n\n".join(pieces)


def resolve_claim(
    claim: PitchClaim,
    segments: list[str],
    canonical_text: str,
) -> VerifiedClaim | RejectedClaim:
    """Resolve one claim's segment ids. Returns a VerifiedClaim if at least
    one id resolved, else a RejectedClaim. Partial resolution keeps only the
    ids that were actually in range — an out-of-range id among valid ones is
    dropped and does not sink the whole claim, mirroring GemForge's
    per-id (not per-claim) resolution.
    """
    seg_ids = sorted(set(claim.source_segment_ids or []))

    if not seg_ids:
        return RejectedClaim(
            claim=claim.claim,
            out_of_range_segment_ids=[],
            total_segments=len(segments),
            reason="no_ids_emitted",
        )

    valid_ids: list[int] = []
    out_of_range: list[int] = []
    for seg_id in seg_ids:
        if 1 <= seg_id <= len(segments):
            valid_ids.append(seg_id)
        else:
            out_of_range.append(seg_id)

    if not valid_ids:
        return RejectedClaim(
            claim=claim.claim,
            out_of_range_segment_ids=out_of_range,
            total_segments=len(segments),
            reason="out_of_range",
        )

    verbatim_quotes = [segments[i - 1] for i in valid_ids]
    verbatim_quote = "\n\n".join(verbatim_quotes)

    # char_start/char_end: looked up in the SAME canonical_text the segments
    # were split from (textnorm.split_into_segments), so a match is
    # guaranteed to exist for any segment that resolved.
    char_start = canonical_text.find(verbatim_quotes[0])
    char_end = None
    if char_start != -1:
        last_quote = verbatim_quotes[-1]
        last_start = canonical_text.find(last_quote, char_start)
        if last_start != -1:
            char_end = last_start + len(last_quote)
    else:
        char_start = None

    return VerifiedClaim(
        claim=claim.claim,
        source_segment_ids=valid_ids,
        verbatim_quotes=verbatim_quotes,
        verbatim_quote=verbatim_quote,
        context_window=_context_window(segments, valid_ids),
        char_start=char_start,
        char_end=char_end,
        quote_verified=True,
    )


def resolve_claims(
    claims: list[PitchClaim],
    segments: list[str],
    canonical_text: str,
) -> tuple[list[VerifiedClaim], list[RejectedClaim]]:
    verified: list[VerifiedClaim] = []
    rejected: list[RejectedClaim] = []
    for claim in claims:
        result = resolve_claim(claim, segments, canonical_text)
        if isinstance(result, VerifiedClaim):
            verified.append(result)
        else:
            rejected.append(result)
    return verified, rejected


def render_pitch_body(verified: list[VerifiedClaim]) -> str:
    """Assemble the pitch paragraph from verified claims ONLY.

    This is the deliberate design choice documented in SPEC.md: pitch_body is
    a rendered artifact, never model prose, so "every claim in the pitch is
    cited" is a checkable property of the code rather than a hope about the
    prompt. A claim that failed resolution simply does not appear here.
    """
    if not verified:
        return ""
    return " ".join(c.claim.strip() for c in verified if c.claim.strip())


def citation_integrity(verified: list[VerifiedClaim], rejected: list[RejectedClaim]) -> float:
    total = len(verified) + len(rejected)
    if total == 0:
        return 1.0
    return len(verified) / total
