"""Single place for mode, model ids, thresholds, and the frozen clock.

MODE controls the LLM boundary in llm.py:
  replay  (default) — read-only from fixtures/llm/*.json; a cache miss is a
                       hard error. No API key required. Used in CI, in the
                       deployed HF Space by default, and by anyone cloning
                       this repo with no key configured.
  record             — call the live API and WRITE fixtures. Used once,
                       locally, by whoever built the fixture set.
  live               — call the live API, no writes. Requires ANTHROPIC_API_KEY.
"""

from __future__ import annotations

import os
from pathlib import Path

MODE = os.environ.get("HOOKLINE_MODE", "replay").lower()
assert MODE in {"replay", "record", "live"}, f"invalid HOOKLINE_MODE: {MODE!r}"

ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = ROOT / "fixtures"
LLM_FIXTURE_DIR = FIXTURES_DIR / "llm"
FEEDS_FIXTURE_DIR = FIXTURES_DIR / "feeds"
ARTICLES_FIXTURE_DIR = FIXTURES_DIR / "articles"
INJECTION_FIXTURE_DIR = FIXTURES_DIR / "injection"
CLIENTS_DIR = ROOT / "clients"

# Groq's free-tier, OpenAI-compatible API. Two model tiers mirror the
# original design intent (a cheap fast scorer, a stronger pitch drafter)
# even though both happen to be free on Groq today -- see evals/run_eval.py
# for why reporting cost-per-board is still worth doing regardless.
# Model availability on Groq's catalog shifts; confirmed live against
# client.models.list() at build time (see AGENT_LOG.md) rather than assumed.
SCORE_MODEL = "openai/gpt-oss-20b"
PITCH_MODEL = "openai/gpt-oss-120b"
# gpt-oss models spend part of max_tokens on internal reasoning before the
# visible JSON output, so these are set well above the visible-output size
# alone would suggest -- 400/700 caused hard "max tokens reached before
# generating a valid document" errors during recording; see AGENT_LOG.md.
MAX_TOKENS_SCORE = 1200
MAX_TOKENS_PITCH = 2000

# Below this relevance score, an article is scored but does not become a
# hook card — it's counted in `abstained`. Tuned against evals/golden_pairs.jsonl;
# see evals/scorecard.md for the false-hook-rate this threshold produces.
HOOK_RELEVANCE_THRESHOLD = 55

# ProPublica long-form pieces in the fixture set run up to 136 segments --
# sending all of them to the model on every score+pitch call was needlessly
# slow and expensive during recording (see AGENT_LOG.md) for a newsjacking
# tool whose relevant signal is almost always in the lead paragraphs. Segments
# beyond this cap are simply not offered to the model or citable; the
# resolver still only ever sees the same truncated list, so no id can ever
# point past what was actually shown.
MAX_SEGMENTS_PER_ARTICLE = 25

# Published per-1M-token pricing (USD) for the cost-per-board figure in the
# scorecard. Groq's free tier is $0 today; these are the STANDARD (non-free)
# published rates so the number stays meaningful if pricing changes or if
# the same architecture were pointed at a paid model — stated as such in
# README.md rather than reporting a permanent "$0.00".
PRICE_PER_1M_INPUT_USD = {"openai/gpt-oss-20b": 0.10, "openai/gpt-oss-120b": 0.15}
PRICE_PER_1M_OUTPUT_USD = {"openai/gpt-oss-20b": 0.50, "openai/gpt-oss-120b": 0.75}

# Frozen clock for replay mode so byte-identical-output tests don't flap at
# midnight. Anything that wants "now" for a HookBoard.generated_at should
# call config.now(), never datetime.now() directly.
_FROZEN_NOW = "2026-08-20T09:00:00Z"


def now() -> str:
    if MODE == "replay":
        return _FROZEN_NOW
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
