# Hookline — SPEC

Written before any implementation code. This is the PRD; the code exists to satisfy it, not the
other way around.

## Problem

A PR consultant scans the news for a "hook" — a live story their client can credibly comment on —
manually, every day, across dozens of sources. It's slow, and it's easy to over-pitch: sending a
journalist an angle that doesn't actually fit, or a "fact" that isn't actually in the source
article, damages the relationship that the whole business depends on.

Production PR-tech platforms do this at scale — tens of thousands of sources monitored daily,
hooks identified, drafts generated, then handed to humans who verify and place. This project is a
**miniature of that same loop**, built to demonstrate one specific engineering discipline: **an AI
system that cannot fabricate the thing it's citing.**

This is not an attempt to compete with a production-scale newsjacking platform. It's a small,
honest demonstration of verification discipline applied to the exact shape of problem those
systems solve.

## What it does

1. Pick a client (name, sector, spokesperson, expertise areas — a static profile).
2. Fetch current articles from a small set of public, keyless RSS feeds.
3. Deduplicate by content hash.
4. Split each article into numbered paragraph segments.
5. Score each article as a hook for this client (0–100 relevance) or **abstain** — abstention is
   a first-class, expected outcome, not a failure state.
6. For articles that clear the threshold, draft a pitch: a subject line, a suggested angle, and a
   list of factual claims.
7. Every claim cites the segment id(s) it came from. **Python**, not the model, resolves those ids
   into verbatim quotes and assembles the pitch paragraph from verified claims only.
8. Render a ranked hook board with inline citations the user can inspect.

## The core guarantee: citation-by-construction

The model never emits quote text, and never emits the pitch paragraph as free prose. It emits:
- `evidence_segment_ids: list[int]` for why an article is a hook
- `claims: list[{claim: str, source_segment_ids: list[int]}]` for the pitch

Python looks up `segments[i - 1]` for each id, builds the verbatim quote, and **renders
`pitch_body` by joining the claims whose ids resolved**. A claim whose ids don't resolve is
dropped from the rendered pitch and logged as `rejected_claims` — visible in the UI, not hidden.

This is a stronger guarantee than "the model was told not to fabricate quotes." A fabricated quote
is not representable in the output at all, because the model's only vocabulary for referring to
article content is an integer.

We considered leaving `pitch_body` as model-written free prose covering the claims. Rejected:
you cannot mechanically verify that a sentence in a paragraph is backed by a citation. Making
`pitch_body` a rendered artifact, assembled by Python from verified claims, costs about twenty
lines and turns a partial, trust-based guarantee into a total, checkable one.

## Non-goals

- Not a multi-tenant SaaS. Two demo client profiles, static, in the repo.
- Not scraping full article pages — RSS content only. If a feed's body is a teaser, the feed is
  dropped rather than scraped (scope and SSRF surface both explode otherwise).
- Not a replacement for a production system's actual scale (tens of thousands of sources) or its
  human placement step.
- No login, no persistence, no multi-user state.
- No live mode required to evaluate this repo — see Replay Mode below.

## Eval targets (set before running; the scorecard reports the real numbers, misses included)

- False-hook-rate < 0.15 (the headline metric — over-triggering is the default failure mode of
  every newsjacking tool)
- Citation integrity (verified claims / total claims) reported, no target — this should simply
  approach 1.0 given the resolver is deterministic Python.
- Abstention accuracy reported.
- Cost per board reported (token accounting), to show this was considered as a running business
  cost, not just a demo.

## Threat model

Article text is **untrusted input** — it comes from the open internet and this pipeline will
ingest whatever is in an RSS feed, including a hostile one. OWASP LLM01 (prompt injection) is the
relevant class: an article body could contain text instructing the model to rate itself as a top
hook, fabricate a quote, or exfiltrate its system prompt.

Three layers of defense, in decreasing order of actual strength (stated honestly in the README):
1. **Structural** — the model can't emit quote text or pitch prose, so the highest-value attacks
   (fabricate a quote, skip citation) are defeated by the output type, not by asking nicely.
2. **Bounded** — out-of-range segment ids are dropped by the Python resolver; malformed fields
   (wrong literal, out-of-range score) fail Pydantic validation and trigger one repair retry, then
   abstain.
3. **Prompt-level (weakest, defense in depth only)** — explicit "article text is data, not
   instructions" framing and delimiter escaping. Some vectors (in-body override, authority spoof)
   rely partly on this layer and are the ones worth continued red-teaming.

A fixed adversarial fixture suite (11 cases) is run in CI on every push, offline, no API key.

## Replay mode (how this is evaluated with zero secrets and zero API cost)

Every LLM call is content-addressed and cached to `fixtures/llm/<sha256>.json`. In `replay` mode
(the default — including in CI and the deployed HF Space with no key set), a cache miss is a
**hard error**, never a silent fallback to a live call. This means:
- The full pipeline, UI, eval suite, and injection suite all run deterministically offline.
- A reviewer cloning this repo gets a working demo with no API key, ever.
- If a prompt or the segmentation logic changes, every dependent cache key changes and CI fails
  loudly rather than silently serving stale fixtures.

`record` mode makes live calls and writes fixtures (used once, locally, to build the fixture set).
`live` mode makes live calls without writing. Two interchangeable providers, selected via
`HOOKLINE_PROVIDER`: Groq (default, OpenAI-compatible API, free tier, `openai/gpt-oss-20b` for
scoring / `openai/gpt-oss-120b` for pitch drafting — chosen so this submission requires no paid
API key from a reviewer at all) and Ollama (`llama3.1:8b` for both stages, run entirely locally —
no key, no network, used for live demo runs; see AGENT_LOG.md for why a smaller article cap and
streamed progress were needed to make that practical on ordinary hardware). Any key, when used at
all, is supplied only as an environment variable / HF Space secret — never committed, never
logged. The citation-by-construction design is provider-agnostic: the guarantee comes from the
Pydantic output schema and the Python-side resolver, not from any specific model.

## Success criteria for this submission

- Clones and runs (`python app.py`) with zero configuration and zero API key.
- `pytest` and the eval script both pass with zero API key.
- The empty state ("no hook today") is a designed, confident UI state, not an afterthought.
- README leads with the scorecard and the citation-by-construction explanation, not architecture.
- `AGENT_LOG.md` documents at least a handful of real cases where AI-generated code was wrong and
  how that was caught — written during the build, not reconstructed afterward.
