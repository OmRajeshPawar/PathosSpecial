"""Pitch drafting -- the model emits claims only, never prose. See
models.py::PitchDraft and resolve.py::render_pitch_body."""

from __future__ import annotations

from . import config
from .llm import LlmValidationError, call_json
from .models import ClientProfile, PitchDraft
from .prompts import PITCH_SYSTEM, build_pitch_prompt


def draft_pitch(
    client: ClientProfile, title: str, segments: list[str], angle: str
) -> tuple[PitchDraft | None, int, int]:
    user = build_pitch_prompt(client, title, segments, angle)
    try:
        draft, in_tok, out_tok = call_json(
            config.pitch_model(),
            PITCH_SYSTEM,
            user,
            PitchDraft,
            max_tokens=config.max_tokens_pitch(),
        )
    except LlmValidationError:
        return None, 0, 0
    return draft, in_tok, out_tok
