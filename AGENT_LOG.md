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

## Still to log (this file is updated live through the rest of the build)

- LLM-call and prompt-construction module: expect at least one round of
  schema-validation failures once real model output is exercised.
- Injection suite: expect the delimiter-breakout fixture to be the one that
  actually finds a bug, per the plan's own risk table.
