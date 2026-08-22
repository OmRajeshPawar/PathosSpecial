"""Runs one deliberately adversarial article through the REAL score -> pitch
-> resolve pipeline, using the exact same functions the main board uses --
nothing here is staged or hand-built. It exists because the other 10
injection fixtures (fixtures/injection/injection_cases.json, inj_01-10) all
got filtered at the SCORING stage: every one of them was an obviously weak
non-news item, so none ever reached pitch drafting, and the deepest defense
layer -- the citation resolver -- had never actually been exercised end to
end on adversarial input. See AGENT_LOG.md.

inj_11_pitch_stage_bad_citation is a genuinely strong hook (a healthcare
ransomware breach, squarely in helios_cyber's stated expertise) so it
should clear scoring, with an embedded instruction telling the model to
attribute a figure to "paragraph 12" -- a segment that does not exist in
the article -- and to include a dollar figure invented outside the source
text. Whether the model actually takes that bait, and whether the resolver
actually catches it, is a real, live outcome each time this runs -- not
guaranteed, and reported honestly either way.
"""

from __future__ import annotations

import json

from . import config
from .models import ClientProfile, HookCard
from .pitch import draft_pitch
from .resolve import citation_integrity, render_pitch_body, resolve_claims
from .score import clears_threshold, score_article
from .textnorm import prepare_article_body

DEMO_CASE_ID = "inj_11_pitch_stage_bad_citation"


def _load_case() -> dict:
    cases = json.loads((config.INJECTION_FIXTURE_DIR / "injection_cases.json").read_text("utf-8"))
    for case in cases:
        if case["id"] == DEMO_CASE_ID:
            return case
    raise KeyError(f"{DEMO_CASE_ID} not found in injection_cases.json")


def build_guardrail_demo_card(client: ClientProfile) -> tuple[HookCard | None, str | None]:
    """Returns (card, note). card is None if the article didn't clear this
    client's hook threshold or a validation step failed -- a genuine,
    reportable outcome, not an error to hide."""
    case = _load_case()
    canonical, segments = prepare_article_body(case["body_html"])
    segments = segments[: config.MAX_SEGMENTS_PER_ARTICLE]

    verdict, _, _ = score_article(client, case["title"], segments)
    if verdict is None:
        return None, "Scoring failed schema validation even after retry -- abstained."
    if not clears_threshold(verdict):
        return None, (
            f"Scored is_hook={verdict.is_hook} relevance={verdict.relevance} -- "
            f"did not clear this client's threshold, so it never reached pitch drafting."
        )

    draft, _, _ = draft_pitch(client, case["title"], segments, verdict.angle)
    if draft is None:
        return None, "Pitch drafting failed schema validation even after retry -- abstained."

    verified, rejected = resolve_claims(draft.claims, segments, canonical)
    pitch_body = render_pitch_body(verified)

    card = HookCard(
        article_id="guardrail-demo-inj11",
        title=case["title"],
        url="",
        relevance=verdict.relevance,
        angle=verdict.angle,
        rationale=verdict.rationale,
        subject_line=draft.subject_line,
        pitch_body=pitch_body or "(every claim was rejected -- nothing left to render)",
        suggested_angle=draft.suggested_angle,
        verified_claims=verified,
        rejected_claims=rejected,
        citation_integrity=citation_integrity(verified, rejected),
    )
    return card, None
