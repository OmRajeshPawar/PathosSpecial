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

SCORE_MODEL = "claude-haiku-4-5-20251001"
PITCH_MODEL = "claude-sonnet-4-6"
MAX_TOKENS_SCORE = 400
MAX_TOKENS_PITCH = 700

# Below this relevance score, an article is scored but does not become a
# hook card — it's counted in `abstained`. Tuned against evals/golden_pairs.jsonl;
# see evals/scorecard.md for the false-hook-rate this threshold produces.
HOOK_RELEVANCE_THRESHOLD = 55

# Approximate published per-1M-token pricing (USD) used for the cost-per-board
# figure in the scorecard. Not billing-accurate; illustrative only, and stated
# as such in README.md.
PRICE_PER_1M_INPUT_USD = {"claude-haiku-4-5-20251001": 1.0, "claude-sonnet-4-6": 3.0}
PRICE_PER_1M_OUTPUT_USD = {"claude-haiku-4-5-20251001": 5.0, "claude-sonnet-4-6": 15.0}

# Frozen clock for replay mode so byte-identical-output tests don't flap at
# midnight. Anything that wants "now" for a HookBoard.generated_at should
# call config.now(), never datetime.now() directly.
_FROZEN_NOW = "2026-08-20T09:00:00Z"


def now() -> str:
    if MODE == "replay":
        return _FROZEN_NOW
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
