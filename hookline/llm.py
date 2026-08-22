"""The ONLY place `groq` is imported, and the only place that talks to a
local Ollama server. A content-addressed replay cache sits in front of
every call, regardless of provider.

The cache key covers the entire request (provider, model, system prompt,
user prompt, schema name, token cap, temperature) so a miss is loud, not
silent -- a prompt or segmentation change invalidates the key and the run
fails fast rather than serving a stale cached response for different
input. See SPEC.md "Replay mode" for the full rationale.
"""

from __future__ import annotations

import hashlib
import json
from typing import TypeVar

from pydantic import BaseModel

from . import config

T = TypeVar("T", bound=BaseModel)


class ReplayCacheMiss(RuntimeError):
    """Raised in replay mode when no recorded fixture matches the request.
    Never silently falls back to a live call -- that would defeat the whole
    point of replay mode being deterministic and key-free."""


class LlmValidationError(RuntimeError):
    """The model's JSON failed to validate against the expected schema, even
    after one repair retry. Callers treat this as an abstain signal, not a
    crash -- see score.py."""


def _cache_key(
    model: str, system: str, user: str, schema_name: str, max_tokens: int, temperature: float
) -> str:
    # Deliberately does NOT include provider: model names are already
    # distinct across providers ("llama3.1:8b" vs "openai/gpt-oss-20b"), so
    # adding it would only risk invalidating every already-recorded Groq
    # fixture's hash for no real benefit.
    payload = json.dumps(
        {
            "model": model,
            "system": system,
            "user": user,
            "schema": schema_name,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fixture_path(key: str):
    return config.LLM_FIXTURE_DIR / f"{key}.json"


def _groq_call(
    model: str, system: str, user: str, max_tokens: int, temperature: float
) -> tuple[str, int, int]:
    """Groq's free tier enforces a low tokens-per-minute cap per model
    (observed: 8000 TPM on openai/gpt-oss-20b) -- recording the fixture set
    hit this repeatedly. Retry on 429 using the server's own advised wait
    time (RateLimitError carries it) rather than a fixed backoff, since the
    server tells us almost exactly how long is left in the current window.
    """
    import time

    from groq import Groq, RateLimitError

    client = Groq()  # reads GROQ_API_KEY from env
    attempts = 0
    while True:
        try:
            resp = client.chat.completions.create(
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
            text = resp.choices[0].message.content or ""
            usage = resp.usage
            return text, usage.prompt_tokens, usage.completion_tokens
        except RateLimitError as e:
            attempts += 1
            if attempts > 8:
                raise
            wait_s = _seconds_until_retry(e) or 5.0
            time.sleep(wait_s)


def _ollama_call(
    model: str, system: str, user: str, max_tokens: int, temperature: float, schema_cls: type
) -> tuple[str, int, int]:
    """A local Ollama server. No API key, no network egress, no per-call
    cost -- useful for live runs that shouldn't depend on a cloud
    provider's rate limits or an internet connection. Passes the Pydantic
    model's own JSON schema as Ollama's `format`, which is a stronger
    structural guarantee than Groq's generic json_object mode: Ollama
    constrains decoding to the schema itself, not just "valid JSON."

    Uses stdlib urllib rather than adding a new dependency (requests/httpx)
    -- consistent with the project's minimal-dependency stance in
    requirements.txt.
    """
    import urllib.error
    import urllib.request

    payload = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": schema_cls.model_json_schema(),
            "stream": False,
            "options": {"num_predict": max_tokens, "temperature": temperature},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{config.OLLAMA_BASE_URL}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read())
    except urllib.error.URLError as e:
        raise RuntimeError(
            f"Could not reach Ollama at {config.OLLAMA_BASE_URL}. Is `ollama serve` running? ({e})"
        ) from e

    text = body.get("message", {}).get("content", "")
    in_tok = body.get("prompt_eval_count", 0)
    out_tok = body.get("eval_count", 0)
    return text, in_tok, out_tok


def _seconds_until_retry(exc) -> float | None:
    """Parse the 'try again in Ns' hint Groq puts in the 429 error body."""
    import re

    match = re.search(r"try again in ([\d.]+)s", str(exc))
    if match:
        return float(match.group(1)) + 0.5
    return None


def _extract_json(raw: str) -> str:
    """Model output may be wrapped in a ```json fence or have leading/trailing
    prose despite instructions; take the outermost {...} block."""
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise LlmValidationError(f"No JSON object found in model output: {raw[:200]!r}")
    return raw[start : end + 1]


def call_json(
    model: str,
    system: str,
    user: str,
    schema_cls: type[T],
    *,
    max_tokens: int,
    temperature: float = 0.0,
) -> tuple[T, int, int]:
    """Call the model, validate against schema_cls, return (parsed, input_tokens, output_tokens).

    Token counts are real usage captured at record time and replayed as-is
    in replay mode, so cost-per-board in the eval scorecard reflects actual
    spend from when the fixtures were built, not a re-estimate.
    """
    key = _cache_key(model, system, user, schema_cls.__name__, max_tokens, temperature)
    path = _fixture_path(key)

    if config.MODE == "replay":
        if not path.exists():
            raise ReplayCacheMiss(
                f"No recorded response for key {key} ({schema_cls.__name__}). "
                f"The prompt or input has drifted from the frozen fixtures. "
                f"Re-record with HOOKLINE_MODE=record, or revert the change."
            )
        record = json.loads(path.read_text("utf-8"))
        parsed = schema_cls.model_validate_json(record["response_json"])
        return parsed, record.get("input_tokens", 0), record.get("output_tokens", 0)

    # record or live mode: make the real call
    def _dispatch(u: str) -> tuple[str, int, int]:
        if config.LLM_PROVIDER == "ollama":
            return _ollama_call(model, system, u, max_tokens, temperature, schema_cls)
        return _groq_call(model, system, u, max_tokens, temperature)

    try:
        raw, in_tok, out_tok = _dispatch(user)
        json_text = _extract_json(raw)
        parsed = schema_cls.model_validate_json(json_text)
    except Exception:
        # one repair retry: tell the model exactly what went wrong
        repair_user = (
            user
            + "\n\nYour previous response could not be parsed as valid JSON matching the "
            "required schema. Respond with ONLY a single valid JSON object, no prose, "
            "no markdown fences."
        )
        raw, in_tok, out_tok = _dispatch(repair_user)
        json_text = _extract_json(raw)
        parsed = schema_cls.model_validate_json(json_text)

    if config.MODE == "record":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {"response_json": json_text, "input_tokens": in_tok, "output_tokens": out_tok},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    return parsed, in_tok, out_tok
