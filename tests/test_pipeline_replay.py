"""End-to-end pipeline tests, fully offline (HOOKLINE_MODE=replay). This is
the one file that exercises build_hook_board() itself -- every other test
file covers one module in isolation. Determinism here is the property the
rest of the design promises: same input -> byte-identical output, since
replay is a pure content-addressed cache and config.now() is frozen."""

from __future__ import annotations

import os

os.environ.setdefault("HOOKLINE_MODE", "replay")

from hookline.clients import load_all_clients, load_client  # noqa: E402
from hookline.feeds import fetch_all_feeds  # noqa: E402
from hookline.pipeline import build_hook_board  # noqa: E402


def _articles():
    # RAW (not pre-deduped) fetch -- build_hook_board does its own dedupe
    # internally, and articles_fetched/articles_after_dedupe are only a
    # meaningful pair of numbers to assert on if the input still contains
    # the real fixture set's cross-posted duplicates.
    return fetch_all_feeds()


def test_pipeline_runs_fully_offline_with_no_api_key():
    client = load_client("helios_cyber")
    board = build_hook_board(client, articles=_articles())
    assert board.client_id == "helios_cyber"
    assert board.articles_fetched > 0


def test_pipeline_accounting_invariant_holds():
    """Every deduped article ends up in exactly one bucket: a rendered card,
    or counted as abstained. Nothing should silently vanish."""
    client = load_client("helios_cyber")
    board = build_hook_board(client, articles=_articles())
    assert len(board.cards) + board.abstained == board.articles_after_dedupe


def test_pipeline_dedupes_cross_posted_articles():
    client = load_client("helios_cyber")
    board = build_hook_board(client, articles=_articles())
    # The Guardian cross-posts some stories into multiple feeds (see
    # AGENT_LOG.md) -- articles_after_dedupe must be strictly less than the
    # raw fetch count for this fixture set.
    assert board.articles_after_dedupe < board.articles_fetched


def test_pipeline_cards_sorted_by_relevance_descending():
    client = load_client("helios_cyber")
    board = build_hook_board(client, articles=_articles())
    relevances = [c.relevance for c in board.cards]
    assert relevances == sorted(relevances, reverse=True)


def test_pipeline_output_is_byte_identical_across_runs():
    """The core determinism guarantee: replay mode + frozen clock + stable
    sort key means running the same client against the same articles twice
    produces an identical HookBoard, field for field."""
    client = load_client("northwind_logistics")
    articles = _articles()
    board_a = build_hook_board(client, articles=articles)
    board_b = build_hook_board(client, articles=articles)
    assert board_a.model_dump() == board_b.model_dump()


def test_pipeline_generated_at_uses_frozen_clock_in_replay():
    client = load_client("helios_cyber")
    board = build_hook_board(client, articles=_articles())
    assert board.generated_at == "2026-08-20T09:00:00Z"


def test_every_client_profile_produces_a_valid_board():
    """Both shipped client profiles must run cleanly end to end -- this
    would catch a client YAML that fails to load or crashes the pipeline."""
    for client in load_all_clients():
        board = build_hook_board(client, articles=_articles())
        assert board.client_id == client.client_id
        assert board.cost_usd >= 0


def test_verified_claims_on_every_card_trace_to_real_source_text():
    """Cross-check against resolve.py's own guarantee, but from the
    pipeline's public entrypoint rather than calling resolve_claim directly
    -- confirms the wiring, not just the unit."""
    from hookline.dedupe import dedupe as _d
    from hookline.feeds import fetch_all_feeds as _f
    from hookline.textnorm import prepare_article_body

    client = load_client("helios_cyber")
    articles = _articles()
    board = build_hook_board(client, articles=articles)

    by_id = {a.article_id: a for a in articles}
    for card in board.cards:
        canonical, _ = prepare_article_body(by_id[card.article_id].raw_body)
        for vc in card.verified_claims:
            assert vc.verbatim_quote in canonical
