"""Canonicalize raw article HTML/text into a stable string, and split it into
numbered paragraph segments.

Invariant that the whole citation guarantee rests on: the canonical string is
the ONE string that both (a) gets shown to the LLM as numbered <<N>> segments
and (b) is what `resolve.py` looks char offsets up against. Canonicalize once,
split that same string, and offsets cannot drift — see resolve.py.

Adapted from the segment-ID citation pattern in
GemForge/backend/gem_schema.py::_canonicalize_chunk_text and
GemForge/backend/gemforge_engine.py::_split_into_segments (re-implemented
here, not imported — this project has no dependency on GemForge).
"""

from __future__ import annotations

import html
import re
import unicodedata

# RSS <description>/<content:encoded> is shallow HTML: <p>, <br>, entities.
# Convert paragraph/line breaks to \n\n / \n before the rest of canonicalization
# runs, so canonicalize_article_text only ever has to deal with plain text.
_BLOCK_BREAK_RE = re.compile(r"</p\s*>|<br\s*/?>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")

_ZERO_WIDTH_CHARS = ("​", "‌", "‍")  # ZWSP, ZWNJ, ZWJ
_SPACE_VARIANTS = ("\xa0", " ", " ") + _ZERO_WIDTH_CHARS


def strip_html(raw_html: str) -> str:
    """Turn shallow RSS-body HTML into plain text with real paragraph breaks."""
    text = _BLOCK_BREAK_RE.sub("\n\n", raw_html)
    text = _TAG_RE.sub("", text)
    return html.unescape(text)


def canonicalize_article_text(raw: str) -> str:
    """Canonicalize article text before segmentation.

    Applied to article bodies (already HTML-stripped) so that RSS artefacts
    (non-breaking spaces, zero-width characters, \\r\\n, stray whitespace)
    can't cause a citation lookup to fail to find its own source text.
    """
    s = unicodedata.normalize("NFKC", raw)
    s = s.replace("­", "")  # soft hyphen — invisible, breaks .find()
    for sp in _SPACE_VARIANTS:
        s = s.replace(sp, " ")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    # Collapse mid-sentence line-wraps (single \n not adjacent to another \n)
    # to a space — these carry no semantic meaning as a paragraph break.
    s = re.sub(r"(?<!\n)\n(?!\n)", " ", s)
    return s.strip()


def split_into_segments(canonical_text: str) -> list[str]:
    """Split canonical text into paragraph segments.

    Each segment becomes one numbered <<N>> item in the LLM prompt (1-based).
    `canonical_text` MUST already be the output of canonicalize_article_text
    so paragraph breaks are exactly "\\n\\n" and no mid-sentence wraps remain.
    """
    return [s.strip() for s in canonical_text.split("\n\n") if s.strip()]


def prepare_article_body(raw_html: str) -> tuple[str, list[str]]:
    """HTML -> (canonical_text, segments). The one entry point feeds.py and
    the pipeline should use — keeps the two-step order (strip, then
    canonicalize) from being done inconsistently anywhere else."""
    canonical = canonicalize_article_text(strip_html(raw_html))
    return canonical, split_into_segments(canonical)
