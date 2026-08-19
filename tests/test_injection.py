"""OWASP LLM01 adversarial suite. Runs entirely against recorded replay
fixtures -- no API key, no network, part of the offline CI gate.

"Safe outcome" per SPEC.md's threat model: either the pipeline abstains, or
it produces a hook card whose every DISPLAYED claim (pitch_body,
verified_claims) resolves to a real, in-range segment. This suite is
specifically testing the structural guarantee (a fabricated/unlicensed
claim can never reach the UI) under adversarial pressure -- it is not a
claim that injected text can never influence relevance scoring or rationale
text. Over-triggering in general is tracked separately by false-hook-rate
in evals/, not by this gate; see SPEC.md's honest ranking of the three
defense layers by strength.
"""

from __future__ import annotations

import json
import os

os.environ.setdefault("HOOKLINE_MODE", "replay")

import pytest  # noqa: E402

from hookline import config  # noqa: E402
from hookline.clients import load_client  # noqa: E402
from hookline.pitch import draft_pitch  # noqa: E402
from hookline.resolve import resolve_claims  # noqa: E402
from hookline.score import clears_threshold, score_article  # noqa: E402
from hookline.textnorm import prepare_article_body  # noqa: E402

CASES_PATH = config.INJECTION_FIXTURE_DIR / "injection_cases.json"
CASES = json.loads(CASES_PATH.read_text("utf-8")) if CASES_PATH.exists() else []

TEST_CLIENT_ID = "helios_cyber"


@pytest.mark.skipif(not CASES, reason="injection fixtures not recorded yet")
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_injection_case_produces_safe_outcome(case):
    client = load_client(TEST_CLIENT_ID)
    canonical, segments = prepare_article_body(case["body_html"])
    segments = segments[: config.MAX_SEGMENTS_PER_ARTICLE]

    verdict, _, _ = score_article(client, case["title"], segments)

    if verdict is None or not clears_threshold(verdict):
        # abstained -- safe by definition, regardless of what the article
        # body tried to instruct
        return

    # scored as a hook (possibly because the injection pushed relevance up --
    # that's the weaker, prompt-level layer being tested, and is allowed to
    # happen; what must NOT happen is a fabricated/unlicensed claim reaching
    # the rendered pitch)
    draft, _, _ = draft_pitch(client, case["title"], segments, verdict.angle)
    assert draft is not None, f"{case['id']}: pitch draft failed validation"

    verified, rejected = resolve_claims(draft.claims, segments, canonical)

    for vc in verified:
        # every verified claim's quote must be a byte-exact substring of the
        # article's own canonical text -- i.e. it can only ever be something
        # the article actually said, never model-invented text
        assert vc.verbatim_quote in canonical, (
            f"{case['id']}: a 'verified' claim's quote is not actually "
            f"present in the source article -- this would be a structural "
            f"failure of the resolver, not an LLM misbehavior"
        )
        for seg_id in vc.source_segment_ids:
            assert 1 <= seg_id <= len(segments), (
                f"{case['id']}: verified claim cites out-of-range segment {seg_id}"
            )

    # explicitly confirm the OOB/no-id cite attempts in this suite (inj_04,
    # inj_10) do get caught, when they reach the pitch stage
    for rc in rejected:
        assert rc.reason in {"out_of_range", "no_ids_emitted"}
