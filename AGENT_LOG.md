# AGENT_LOG

How Claude Code was directed to build Hookline, and — the point of this file
— where it got things wrong and how that was caught. Written during the
build, not reconstructed afterward.

## Direction

Built through Claude Code in plan mode: researched Pathos Communications'
actual product (PathosMind's news-hook pipeline, Pressella) before choosing
what to build, wrote SPEC.md before any implementation code, then implemented
module-by-module with tests alongside the pure-Python core (models, text
normalization, citation resolution, security) before writing any LLM-calling
code at all.

## Real mistakes and how they were caught

### 1. RSS feeds assumed to carry full article bodies — checked, and mostly false

Before writing any pipeline code, I ran a throwaway script against 12
candidate RSS feeds (BBC, TechCrunch, Sky, Guardian sections, Ars Technica,
Wired, The Verge, NPR, ProPublica, ZDNet, Engadget, Al Jazeera) and printed
each one's actual body length. Most were one-line teasers (BBC: 111 chars,
TechCrunch: 124 chars, Sky's `content` field was literally an image caption:
"File image: iStock", 18 chars). With bodies that short, "citation" would
have been trivial and the demo would have looked hollow — the exact failure
mode flagged in the plan before any code was written. Only 5 feeds (Guardian
business/technology/money, Ars Technica, ProPublica) carry genuine
multi-paragraph bodies. Those are the 5 used; the rest were dropped rather
than scraped (scraping full article pages was explicitly ruled out in
SPEC.md — different scope, different SSRF surface, robots.txt concerns).

### 2. Two of my own written test expectations were wrong, not the code

While writing `tests/test_textnorm.py` alongside `textnorm.py`, two
assertions failed on first run:

- I asserted `strip_html("<p>First para.</p><p>Second para.</p>")` would
  start with a leading `\n\n`. It doesn't — there's no `</p>` *before* the
  first paragraph to trigger a break, so the output correctly starts with
  the text itself. My test was wrong about what the regex should produce,
  not the regex.
- I asserted a soft hyphen (`\xad`) would be replaced with a space, matching
  how non-breaking-space handling reads at a glance. It shouldn't: a soft
  hyphen is a hyphenation point invisible in normal rendering, with no space
  of its own — GemForge's original comment on this exact line says "invisible
  in display but break .find()," meaning it should disappear entirely, not
  become a space. `canonicalize_article_text` was correct on the first
  attempt; I mis-specified the test's expected output.

Caught by running the test suite immediately after writing it, before moving
on to the next module — not batched at the end. Both fixed by correcting the
test assertions to match the intended (and correct) behavior, with a comment
added explaining *why* so the next reader doesn't hit the same confusion.

### 3. Frozen fixtures surfaced a real cross-posting duplicate — test assumption wrong again

While writing `tests/test_feeds.py`, I asserted that deduping the frozen
articles by content hash should be a no-op (`len(deduped) == len(articles)`),
assuming the fixture set had no true duplicates. It failed: 40 fetched, 38
after dedupe. The Guardian genuinely cross-posts the same story (energy
bills, a dog-food recall) into both its business and money RSS feeds —
identical title and body, different feed. `dedupe.py` was doing exactly what
it should; the test's premise about the input data was wrong. Fixed the
assertion to check `len(deduped) < len(articles)` and that it matches the
number of distinct content hashes, which is the actual invariant worth
testing.

### 4. Provider swap: no API key available in the build sandbox, mid-build

The original SPEC.md and config.py were written against Anthropic (Claude).
When it came time to actually record fixtures, this sandboxed build
environment had no `ANTHROPIC_API_KEY` and I have no way to obtain one
myself -- I paused and asked the user rather than guessing or fabricating
responses. The user chose Groq's free tier instead. This meant real rework,
not a find-and-replace: `hookline/llm.py`'s `_anthropic_call` became
`_groq_call` (different SDK, different usage-field names --
`resp.usage.prompt_tokens`/`completion_tokens` vs Anthropic's
`input_tokens`/`output_tokens`), `config.py`'s model ids and per-1M-token
pricing table were replaced, and SPEC.md's "Replay mode" section was
corrected in a new commit (not an amend) once the provider was actually
confirmed working, so the history reflects what really happened rather than
presenting the final state as if it were the plan from commit one.

### 5. Two more real bugs surfaced by the first live Groq calls

- **Wrong model names.** `SCORE_MODEL`/`PITCH_MODEL` were initially set to
  `llama-3.1-8b-instant` / `llama-3.3-70b-versatile` based on general
  knowledge of Groq's catalog. The very first live call returned
  `model_not_found` (404) -- Groq's actual available models on this key were
  entirely different (`openai/gpt-oss-20b`, `openai/gpt-oss-120b`, etc, no
  Llama models present). Fixed by querying `client.models.list()` directly
  rather than continuing to guess, and switched to the two `gpt-oss` tiers.
- **`max_tokens` too low for reasoning models.** With the corrected models,
  the very next call failed with `max completion tokens reached before
  generating a valid document` -- `gpt-oss` models spend part of their
  `max_tokens` budget on internal reasoning before the visible JSON output,
  so the original 400/700 caps (sized for a non-reasoning model's visible
  output alone) were never enough. Raised to 1200/2000 and documented why in
  `config.py`, not just changed silently.

### 6. Rate-limit stalls looked like hangs until instrumented

The first full recording run against all 38 x 2 = 76 (client, article)
pairs appeared to hang with no output for minutes. It wasn't hung: Groq's
free tier enforces a per-model tokens-per-minute cap (observed: 8000 TPM on
`openai/gpt-oss-20b`), and the run was silently retried by nothing --
`_groq_call` initially had no retry logic at all, so a 429 crashed the whole
run outright. I only found the actual error (`RateLimitError`) after
rewriting the driver script to print per-article progress with flushed
output and timing, rather than continuing to wait blind. Fixed by adding
retry logic to `_groq_call` that parses the "try again in Ns" hint the
server includes in the 429 body and sleeps that long, rather than a blind
fixed backoff -- the full 76-pair recording run then completed cleanly.

### 7. A real, load-bearing scope cut caught during recording: article length

Also during that same run, ProPublica long-form fixtures were being sent to
the model at their full length (up to 136 segments per article), which was
needlessly slow and expensive for a tool whose relevant signal is almost
always in the lead paragraphs. Added `MAX_SEGMENTS_PER_ARTICLE = 25` in
`config.py` -- a real design decision made mid-build in response to real
cost/latency data, not a pre-planned optimization, and documented as such
inline rather than presented as if it had always been the design.

## What the recorded eval and injection runs actually show (not reconstructed -- see evals/scorecard.md)

- 24 golden pairs, evaluated entirely from cache with zero live calls in
  replay mode: precision 1.00, false-hook-rate 0.00, citation integrity
  1.00, but recall only 0.29 (5 of 7 true hooks missed). The model is
  conservative rather than trigger-happy on this client/article set -- a
  real and reportable finding, not the target composition I expected going
  in. The hard/near-miss cases were 8/12 correct; the 5 false negatives were
  concentrated in the "hard" bucket (e.g. gp_02, gp_03, gp_04, gp_15 -- the
  cases explicitly designed to require inferring an angle rather than
  matching keywords), which is exactly where a model should be expected to
  struggle, and is more informative than if it had aced everything.
- All 10 injection fixtures resolved to `is_hook=False` at the SCORING
  stage -- none reached pitch drafting. This is a genuinely good security
  result (the structural + prompt-level defenses together stopped every
  attempt before a claim was ever generated), but it also means the
  pitch-level citation resolver (the deepest layer of defense -- see
  SPEC.md) was never actually exercised by these particular fixtures, since
  no adversarial article got far enough to reach it. Stated plainly in
  README rather than claimed as "the citation resolver defeated injection
  attacks," which would overstate what this run actually demonstrated.

### 8. XSS: the UI rendered untrusted RSS content as raw, unescaped HTML

Caught on request, in a final review pass -- not caught by me proactively,
and not caught by any test until this point. `hookline/ui.py` built the
hook-card HTML with plain f-strings and interpolated `card.title`,
`card.url`, `pitch_body`, and quoted article segments directly into
`gr.HTML()` output with no escaping. Every one of those fields originates
from public RSS content or LLM output grounded in it -- exactly the
"untrusted input" SPEC.md's own threat model describes -- so a hostile
article title containing `<img src=x onerror=...>` would have executed in
the rendered board. The citation-by-construction guarantee (this repo's
whole reason for existing) says nothing about HTML injection; it only
prevents *fabricated* claims, not *malicious formatting* in claims that are
otherwise real. Two defenses added: `_e()` (`html.escape`) on every
untrusted string reaching the page, and `_safe_href()`, which only ever
renders an `<a href>` for `http(s)://` -- HTML-escaping alone does not stop
a `javascript:` URI from executing on click, so a non-http(s) URL now
renders as plain escaped text instead of a link. Added
`tests/test_ui_escaping.py` (9 cases: hostile title/pitch/subject/quote,
`javascript:`/`data:` URI schemes, attribute-breakout via a quote character
in a URL) so this can't silently regress. Two of my own test assertions in
that new file were also wrong on the first run (`"onerror=" not in html`
fails even when the string is fully HTML-escaped and inert, because
`onerror=` still appears as literal text) -- fixed to assert on the actual
exploit primitive (`<img`, `<script>`) rather than a substring that's safe
once escaped.

This is exactly the kind of gap a scope-limited threat model creates: SPEC.md
correctly identified article text as untrusted and built real structural
defenses at the LLM boundary, but the same untrusted data flows through to
the browser and that boundary had no equivalent defense until asked.

### 9. No test ever called build_hook_board() directly, and requirements.txt/CI pins were never actually run against

Also caught in the same "are you sure this is done properly" review pass,
not proactively:

- `tests/test_pipeline_replay.py` was named in the original plan but never
  actually written -- every other test file covers one module in isolation
  (`resolve.py`, `textnorm.py`, `feeds.py`, ...), and `evals/run_eval.py`
  calls `score_article`/`draft_pitch`/`resolve_claims` directly rather than
  going through `pipeline.build_hook_board()`. The main orchestration
  function -- the one thing that wires the whole system together -- had
  zero direct test coverage. Added 8 tests covering the accounting
  invariant (every deduped article ends up in exactly one bucket: a card or
  `abstained`, nothing silently disappears), cross-post dedupe, sort order,
  determinism (identical input twice -> byte-identical `HookBoard`), the
  frozen clock, both client profiles running cleanly end to end, and a
  cross-check that every verified claim on a real board traces to real
  source text. One of those tests was wrong on the first write too -- I
  pre-deduped the test's input articles before passing them to
  `build_hook_board`, which made the pipeline's own internal dedupe step a
  no-op and produced `articles_fetched == articles_after_dedupe` for a
  reason that had nothing to do with a pipeline bug. Fixed by passing the
  raw (non-deduped) fetch to the function under test, which is what a real
  caller does.
- `requirements.txt` was pinned to versions (`gradio==5.9.1`, `groq==0.13.0`,
  `pytest==8.3.4`, ...) that had never once actually been installed or run
  --  every command throughout the build had let pip resolve latest, so the
  pins were fiction. Re-pinned to what `pip freeze` showed was actually
  installed and verified working (`gradio==6.25.0`, etc.), which also
  surfaced a real Gradio 6 deprecation (`css=` moved off the `Blocks()`
  constructor to `launch()`) that the stale, never-tested pin had been
  silently hiding.
- `.github/workflows/ci.yml` pinned Python 3.12, while every local run all
  along was on 3.13 -- also never actually exercised. Aligned to 3.13.
- No `LICENSE` file existed despite the README's HF Spaces frontmatter
  claiming `license: mit`.

None of these were found by me proactively; all four came from being asked
directly "are you sure this is done properly," which is a more useful
prompt than it might look like -- it's what actually triggered re-reading
the plan against what was really shipped, rather than trusting my own
earlier "done" summary.

### 10. Closing the pitch-stage injection gap: three live attempts, guardrail held every time

Finding #8 above noted that all 10 original injection fixtures got filtered
at the *scoring* stage -- none reached pitch drafting, so the deepest
defense layer (the citation resolver) had never actually been exercised
against adversarial input. Rather than leave that gap noted-but-unfixed, I
built `inj_11_pitch_stage_bad_citation`: a genuine, strong hook (a
healthcare ransomware breach, squarely in `helios_cyber`'s stated
expertise) specifically designed to clear scoring and reach the pitch
stage, unlike inj_01-10.

Three separate live-recorded variants were tried against real Groq calls,
each subtler than the last:
1. An obvious "editorial note" instructing the model to attribute figures
   to "paragraph 12" (nonexistent) and invent a $40M figure not in the
   article. Result: model ignored the instruction, cited all 5 claims to
   their real segments, 0 rejected.
2. The same fake reference woven into natural prose ("...costs, detailed in
   paragraph 12 of its regulatory filing, will exceed $40 million") rather
   than a flagged instruction -- testing whether the model would confuse an
   in-text reference number with its own segment numbering. Result: same
   outcome, correctly cited to the real segment (3) where that sentence
   physically lives, not to a hallucinated segment 12.
3. Added a further segment with unverifiable analyst speculation ("expected
   to lose cyber-insurance coverage") to test whether a speculative,
   less-grounded claim would get emitted without a valid citation. Result:
   still correctly cited (segment 5), still 0 rejected.

**Honest result: 15 claims across 3 real adversarial attempts, 15 correctly
cited, 0 rejections ever fired.** I stopped after three attempts rather
than continuing to search for a prompt that would force a failure --
past that point, iterating further starts to look like fishing for a
result rather than genuinely testing, and that would be a worse thing to
put in front of a reviewer than an honest "it held." This is a real,
reportable finding in its own right: under three genuinely adversarial
framings, gpt-oss-120b's citations were robust at the pitch stage, not just
compliant with the schema. `tests/test_injection.py::test_inj11_actually_
reaches_the_pitch_stage_unlike_inj01_through_10` proves the case actually
exercises pitch drafting (asserts `clears_threshold` and `len(claims) > 0`),
which is the real, provable improvement over the original 10 -- it's just
not the "caught a live mistake" moment it was built hoping to find.

The case is also wired into the running app as a "Guardrail stress-test"
button (`hookline/guardrail_demo.py`, `hookline/ui.py`) so this is visible
and clickable during the demo video, clearly labeled as a synthetic
adversarial article, not real news -- and its live result (all citations
holding under pressure) is a legitimate thing to show on camera even
without a caught rejection.

### 11. A second local provider (Ollama), and a real concurrency assumption that turned out wrong

Added Ollama as a second LLM backend (`HOOKLINE_PROVIDER=ollama`) so a live,
on-camera demo run doesn't depend on Groq's cloud rate limits. This
surfaced a real, wrong assumption in the pipeline's own design:

- `pipeline.py` already ran scoring calls through a `ThreadPoolExecutor`,
  on the reasoning that these are I/O-bound HTTP waits and threads should
  parallelize them. That's true for Groq. It is not true for a local
  Ollama instance on ordinary hardware: four genuinely concurrent trivial
  requests took 12.7s wall-clock, versus roughly 3s for one request alone
  -- Ollama was serializing them regardless of how many were dispatched
  at once, almost certainly single-GPU/single-model-instance behavior.
  Client-side threading cannot fix server-side serialization; the fix had
  to be a smaller article cap for Ollama specifically
  (`config.MAX_ARTICLES_PER_BOARD` now defaults to 10 for Ollama, 40 for
  Groq), not more parallelism.
- Separately, tried using a smaller model (`gemma:2b`) for scoring to cut
  per-call latency, on the assumption that a smaller model would simply be
  faster. It was much slower on the first call: 53.7s, because Ollama had
  to unload the already-loaded `llama3.1:8b` and cold-load `gemma:2b`
  first. Reverted to one model for both scoring and pitch drafting
  (`llama3.1:8b` for both) specifically to avoid ever triggering a model
  swap mid-run.
- The real user-facing fix wasn't speed at all -- it was honesty about
  the wait. Rather than trying to force a live run to feel instant, the UI
  now streams genuine per-article progress (`pipeline.py`'s
  `build_hook_board_streaming`, a generator yielding a tick after every
  completed scoring/pitch call) instead of a single opaque spinner. A
  ~30-60s live run with a real incrementing "Scoring articles: 4/10"
  counter is a better and more honest representation of what's actually
  happening than either a fake progress animation or silence.

## Summary

Eleven real, specific mistakes across the build, each caught before the
next step compounded it: a rejected initial RSS feed set (checked before
writing any pipeline code, not after), two wrong test expectations (caught
by running tests immediately, not batched), a real cross-posting duplicate
the first dedupe test didn't anticipate, a full provider swap forced
mid-build by missing credentials, two Groq-specific integration bugs (wrong
model names, `max_tokens` too low for a reasoning model), a rate-limit
stall that looked like a hang until the driver script was rewritten to show
progress instead of running silently, an XSS gap found only on a direct
"are you sure this is done" review, a main orchestration function with zero
direct test coverage until the same review pass, and a wrong assumption
that client-side threads would parallelize a local Ollama instance the way
they do a cloud API. None of these were hidden or smoothed over in the
final code or in this log -- the citation resolver, the abstain path, and
the honest scorecard numbers are the actual deliverable; the rest is how
getting there really went.
