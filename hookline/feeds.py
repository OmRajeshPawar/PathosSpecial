"""Fetch RSS feeds and turn entries into RawArticle records.

In replay/record mode we still parse real bytes through the real
feedparser — replay reads frozen XML off disk rather than stubbing at the
RawArticle level, so a feed-parsing bug is still exercised by the offline
test suite (see fixtures/feeds/*.xml and config.MODE).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from . import config
from .dedupe import content_hash
from .models import RawArticle
from .security import validate_public_https_url
from .textnorm import canonicalize_article_text, strip_html

# Only feeds verified (see AGENT_LOG.md) to carry full multi-paragraph
# bodies via <content:encoded> or a substantial <description>. Feeds that
# turned out to be one-line teasers (BBC, TechCrunch, Sky, Wired, ZDNet,
# Engadget, Al Jazeera) were dropped rather than scraped for full pages —
# see SPEC.md non-goals.
FEEDS: dict[str, str] = {
    "guardian_business": "https://www.theguardian.com/uk/business/rss",
    "guardian_technology": "https://www.theguardian.com/uk/technology/rss",
    "guardian_money": "https://www.theguardian.com/money/rss",
    "arstechnica": "https://feeds.arstechnica.com/arstechnica/index",
    "propublica": "https://www.propublica.org/feeds/propublica/main",
}


@dataclass
class FeedFetchResult:
    feed_id: str
    articles: list[RawArticle]


def _entry_body(entry) -> str:
    if hasattr(entry, "content") and entry.content:
        return entry.content[0].value
    return getattr(entry, "summary", "") or ""


def _article_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def _entry_to_article(feed_id: str, entry) -> RawArticle | None:
    url = getattr(entry, "link", None)
    title = getattr(entry, "title", None)
    if not url or not title:
        return None
    raw_body = _entry_body(entry)
    if not raw_body.strip():
        return None
    canonical = canonicalize_article_text(strip_html(raw_body))
    return RawArticle(
        article_id=_article_id(url),
        feed_id=feed_id,
        url=url,
        title=title.strip(),
        published=getattr(entry, "published", None),
        raw_body=raw_body,
        content_hash=content_hash(title, canonical),
    )


def fetch_feed(feed_id: str, url: str) -> FeedFetchResult:
    """Fetch one feed and parse its entries into RawArticle records.

    replay mode: read frozen bytes from fixtures/feeds/<feed_id>.xml.
    live/record mode: validate the URL against the SSRF guard, then let
    feedparser do the actual HTTP fetch.
    """
    import feedparser

    if config.MODE == "replay":
        path = config.FEEDS_FIXTURE_DIR / f"{feed_id}.xml"
        if not path.exists():
            raise FileNotFoundError(
                f"No frozen feed fixture for {feed_id!r} at {path}. "
                f"Run in HOOKLINE_MODE=record to (re)freeze it."
            )
        parsed = feedparser.parse(path.read_bytes())
    else:
        validate_public_https_url(url, resolve_dns=True)
        parsed = feedparser.parse(url)

    articles = [a for a in (_entry_to_article(feed_id, e) for e in parsed.entries) if a is not None]
    return FeedFetchResult(feed_id=feed_id, articles=articles)


def fetch_all_feeds() -> list[RawArticle]:
    articles: list[RawArticle] = []
    for feed_id, url in FEEDS.items():
        result = fetch_feed(feed_id, url)
        articles.extend(result.articles)
    return articles
