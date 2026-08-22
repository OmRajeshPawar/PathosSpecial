"""Hook scoring, with abstain as a first-class outcome."""

from __future__ import annotations

from . import config
from .llm import LlmValidationError, call_json
from .models import ClientProfile, HookVerdict
from .prompts import SCORE_SYSTEM, build_score_prompt


def score_article(
    client: ClientProfile, title: str, segments: list[str]
) -> tuple[HookVerdict | None, int, int]:
    """Returns (verdict, input_tokens, output_tokens). verdict is None if the
    model's output failed validation even after the repair retry inside
    call_json -- treated as an abstain, never a crash."""
    user = build_score_prompt(client, title, segments)
    try:
        verdict, in_tok, out_tok = call_json(
            config.score_model(),
            SCORE_SYSTEM,
            user,
            HookVerdict,
            max_tokens=config.max_tokens_score(),
        )
    except LlmValidationError:
        return None, 0, 0
    return verdict, in_tok, out_tok


def clears_threshold(verdict: HookVerdict) -> bool:
    return verdict.is_hook and verdict.relevance >= config.HOOK_RELEVANCE_THRESHOLD
