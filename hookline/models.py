"""Pydantic models. This file IS the citation-by-construction guarantee.

Everything above the line marked "LLM OUTPUT CONTRACT" is safe for the model
to write. Everything below is Python-only: the model has no vocabulary to
construct a VerifiedClaim, a RejectedClaim, or a rendered pitch_body directly.
It can only ever refer to article content by integer segment id.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# ─── Ingest ─────────────────────────────────────────────────────────────


class RawArticle(BaseModel):
    article_id: str  # sha256(canonical_url)[:16] — stable across runs
    feed_id: str
    url: str
    title: str
    published: str | None = None  # ISO8601 or None
    raw_body: str  # HTML as it came off the wire, untouched
    content_hash: str  # sha256(title + canonical_body) — dedupe key


class SegmentedArticle(BaseModel):
    """canonical_text is THE string. segments is exactly
    canonical_text.split("\\n\\n") (blank-stripped). Never re-derive one from
    the other anywhere else in the codebase — that is how char offsets drift.
    """

    article_id: str
    title: str
    url: str
    canonical_text: str
    segments: list[str]  # 0-indexed here; the LLM sees 1-based <<N>>


# ─── LLM OUTPUT CONTRACT — no free text that asserts a fact about the article ──


class HookVerdict(BaseModel):
    """The model may write prose in `rationale` — that's an opinion about
    fit, not a factual claim about the article's content — but every
    reference to what the article actually says is an integer id."""

    model_config = ConfigDict(extra="ignore")

    is_hook: bool
    relevance: int = Field(ge=0, le=100)
    angle: Literal[
        "expert_commentary",
        "data_point",
        "contrarian_take",
        "trend_context",
        "regulatory_reaction",
    ]
    rationale: str = Field(max_length=400)
    evidence_segment_ids: list[int] = Field(default_factory=list)


class PitchClaim(BaseModel):
    """One factual assertion for the pitch. `claim` is the consultant's own
    paraphrase; `source_segment_ids` is what licenses using it at all."""

    model_config = ConfigDict(extra="ignore")

    claim: str = Field(max_length=300)
    source_segment_ids: list[int] = Field(default_factory=list)


class PitchDraft(BaseModel):
    """Note: no `pitch_body` field here. The pitch paragraph is never model
    prose — resolve.py renders it from `claims` after verification. See
    SPEC.md for why that's a deliberate, not incidental, design choice."""

    model_config = ConfigDict(extra="ignore")

    subject_line: str = Field(max_length=120)
    suggested_angle: str = Field(max_length=300)
    claims: list[PitchClaim] = Field(default_factory=list)


# ─── PYTHON-ONLY. The LLM never constructs these. ──────────────────────────


class VerifiedClaim(BaseModel):
    claim: str
    source_segment_ids: list[int]  # only the ids that actually resolved
    verbatim_quotes: list[str]  # Python lookup: segments[i - 1]
    verbatim_quote: str  # "\n\n".join(verbatim_quotes)
    context_window: str  # preceding segment + range, display only
    char_start: int | None
    char_end: int | None
    quote_verified: bool  # True iff >=1 id resolved


class RejectedClaim(BaseModel):
    """Surfaced in the UI, not hidden. A measured failure rate is a feature
    of this build, not an admission against interest."""

    claim: str
    out_of_range_segment_ids: list[int]
    total_segments: int
    reason: Literal["out_of_range", "no_ids_emitted"]


class HookCard(BaseModel):
    article_id: str
    title: str
    url: str
    relevance: int
    angle: str
    rationale: str
    subject_line: str
    pitch_body: str  # rendered by resolve.py, never model output
    suggested_angle: str
    verified_claims: list[VerifiedClaim]
    rejected_claims: list[RejectedClaim]
    citation_integrity: float  # verified / (verified + rejected), 1.0 if none


class ClosestMiss(BaseModel):
    """Shown only in the empty state, only when board.cards is empty. This
    is deliberately NOT a pitch: it never went through draft_pitch or
    resolve_claims, so there are no citations to show and none are implied.
    It's just the highest-scoring article among today's abstains, with the
    model's own scoring rationale -- the same honest signal a human PR
    consultant would want when nothing clears the bar: "here's the closest
    thing, and here's specifically why it didn't make the cut."""

    article_id: str
    title: str
    url: str
    relevance: int
    rationale: str


class HookBoard(BaseModel):
    client_id: str
    generated_at: str
    articles_fetched: int
    articles_after_dedupe: int
    articles_scored: int
    abstained: int
    claims_verified: int
    claims_rejected: int
    cost_usd: float
    cards: list[HookCard]  # ranked desc by (relevance, article_id)
    abstain_reason: str | None = None  # populated iff cards == []
    closest_miss: ClosestMiss | None = None  # populated iff cards == [] and at least one article scored


# ─── Client profile ─────────────────────────────────────────────────────


class ClientProfile(BaseModel):
    client_id: str
    name: str
    sector: str
    spokesperson: str
    spokesperson_title: str
    expertise: list[str]
    pitch_context: str  # short paragraph the scorer/pitcher is grounded in
