import os

os.environ.setdefault("HOOKLINE_MODE", "replay")

from hookline.feeds import FEEDS, fetch_all_feeds, fetch_feed  # noqa: E402


def test_replay_mode_reads_frozen_fixtures_no_network():
    articles = fetch_all_feeds()
    assert len(articles) > 0
    assert all(a.raw_body for a in articles)
    assert all(a.article_id for a in articles)


def test_every_configured_feed_has_a_frozen_fixture():
    for feed_id in FEEDS:
        result = fetch_feed(feed_id, FEEDS[feed_id])
        assert result.articles, f"{feed_id} produced no articles from its fixture"


def test_article_ids_are_stable_across_calls():
    first = fetch_all_feeds()
    second = fetch_all_feeds()
    assert [a.article_id for a in first] == [a.article_id for a in second]


def test_content_hash_dedupes_cross_posted_stories():
    from hookline.dedupe import dedupe

    articles = fetch_all_feeds()
    deduped = dedupe(articles, key=lambda a: a.content_hash)
    # The Guardian cross-posts some stories into both business and money
    # feeds (same title + body, different feed_id) — dedupe is expected to
    # collapse those to one, so this is fewer than the raw fetch count, not
    # equal to it.
    assert len(deduped) < len(articles)
    assert len(deduped) == len({a.content_hash for a in articles})
