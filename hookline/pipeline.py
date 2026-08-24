"""fetch -> dedupe -> segment -> score -> abstain -> pitch -> resolve -> rank

The single function most of the app calls. Deterministic given deterministic
inputs: temperature 0 everywhere, frozen clock in replay, and cards are
sorted by (-relevance, article_id) at the end regardless of completion
order, so equal scores never swap position between runs and parallel
execution can't make the result order-dependent.

Scoring (and, less often, pitch drafting) run concurrently across articles
via a thread pool. This isn't premature optimization: a real live model
call takes several seconds, and scoring ~40 articles one at a time would
take minutes, which is a genuinely bad experience whether that's a
reviewer waiting on a Space or someone narrating a live demo. Threads
(not processes) are correct here because every call is I/O-bound waiting
on an HTTP response; the GIL is released during that wait.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import config
from .dedupe import dedupe
from .feeds import fetch_all_feeds
from .models import ClientProfile, ClosestMiss, HookBoard, HookCard, RawArticle
from .pitch import draft_pitch
from .resolve import citation_integrity, render_pitch_body, resolve_claims
from .score import clears_threshold, score_article
from .textnorm import prepare_article_body


def _cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_price = config.PRICE_PER_1M_INPUT_USD.get(model, 0.0)
    out_price = config.PRICE_PER_1M_OUTPUT_USD.get(model, 0.0)
    return (input_tokens / 1_000_000) * in_price + (output_tokens / 1_000_000) * out_price


class _ScoredArticle:
    __slots__ = ("article", "canonical", "segments", "verdict", "cost", "hook")

    def __init__(self, article, canonical, segments, verdict, cost, hook):
        self.article = article
        self.canonical = canonical
        self.segments = segments
        self.verdict = verdict
        self.cost = cost
        self.hook = hook  # True/False/None(abstain, no valid verdict)


def _score_one(client: ClientProfile, article: RawArticle) -> _ScoredArticle:
    canonical, segments = prepare_article_body(article.raw_body)
    if not segments:
        return _ScoredArticle(article, canonical, segments, None, 0.0, hook=None)
    segments = segments[: config.MAX_SEGMENTS_PER_ARTICLE]

    verdict, in_tok, out_tok = score_article(client, article.title, segments)
    cost = _cost_usd(config.score_model(), in_tok, out_tok)

    if verdict is None:
        return _ScoredArticle(article, canonical, segments, None, cost, hook=None)
    return _ScoredArticle(
        article, canonical, segments, verdict, cost, hook=clears_threshold(verdict)
    )


def _pitch_one(client: ClientProfile, scored: _ScoredArticle) -> tuple[HookCard | None, float]:
    article, canonical, segments, verdict = (
        scored.article,
        scored.canonical,
        scored.segments,
        scored.verdict,
    )
    draft, p_in_tok, p_out_tok = draft_pitch(client, article.title, segments, verdict.angle)
    cost = _cost_usd(config.pitch_model(), p_in_tok, p_out_tok)

    if draft is None:
        # scored as a hook but the pitch draft itself failed validation
        # even after repair -- fail closed, don't show a broken card
        return None, cost

    verified, rejected = resolve_claims(draft.claims, segments, canonical)
    pitch_body = render_pitch_body(verified)
    if not pitch_body:
        # every claim failed to resolve -- nothing left to pitch,
        # abstain rather than show an empty card with a subject line
        # and no substance
        return None, cost

    card = HookCard(
        article_id=article.article_id,
        title=article.title,
        url=article.url,
        relevance=verdict.relevance,
        angle=verdict.angle,
        rationale=verdict.rationale,
        subject_line=draft.subject_line,
        pitch_body=pitch_body,
        suggested_angle=draft.suggested_angle,
        verified_claims=verified,
        rejected_claims=rejected,
        citation_integrity=citation_integrity(verified, rejected),
    )
    return card, cost


class BoardProgress:
    """One tick of progress during a streaming build_hook_board_streaming()
    run: how many articles have been scored so far, out of how many, and
    (once pitch drafting starts) the same for that stage. A UI can render
    this as a live counter instead of a single opaque wait -- which matters
    for real live calls (Ollama/Groq), where scoring alone can take real
    seconds per article and a static spinner would be a worse, less honest
    representation of what's actually happening than an incrementing count."""

    __slots__ = ("stage", "done", "total", "board")

    def __init__(self, stage: str, done: int, total: int, board: HookBoard | None = None):
        self.stage = stage  # "scoring" | "pitching" | "done"
        self.done = done
        self.total = total
        self.board = board  # only set when stage == "done"


def build_hook_board_streaming(
    client: ClientProfile, articles: list[RawArticle] | None = None
) -> Iterator[BoardProgress]:
    """Same pipeline as build_hook_board(), but yields a BoardProgress after
    each article finishes scoring (and each pitch draft finishes), so a
    caller can show real incremental progress. In replay mode this still
    yields real per-article ticks -- it's just fast enough (well under a
    second per article) that the ticks arrive almost instantly rather than
    slowly; nothing about the sequence of events is faked either way."""
    if articles is None:
        articles = fetch_all_feeds()
    articles_fetched = len(articles)

    deduped = dedupe(articles, key=lambda a: a.content_hash)
    articles_after_dedupe = len(deduped)

    # See config.MAX_ARTICLES_PER_BOARD: articles_after_dedupe stays the
    # true count, but only this (possibly smaller) subset is actually
    # scored, so a live run stays bounded regardless of how many raw
    # articles a live RSS fetch happened to return.
    to_score = deduped[: config.MAX_ARTICLES_PER_BOARD]
    articles_scored = len(to_score)

    total_cost = 0.0
    scored: list[_ScoredArticle] = []

    with ThreadPoolExecutor(max_workers=config.MAX_PARALLEL_CALLS) as pool:
        futures = {pool.submit(_score_one, client, a): a for a in to_score}
        for future in as_completed(futures):
            scored.append(future.result())
            yield BoardProgress("scoring", len(scored), articles_scored)

    abstained = sum(1 for s in scored if s.hook is not True)
    total_cost += sum(s.cost for s in scored)

    hooks = [s for s in scored if s.hook is True]

    cards: list[HookCard] = []
    total_claims_verified = 0
    total_claims_rejected = 0

    if hooks:
        with ThreadPoolExecutor(max_workers=config.MAX_PARALLEL_CALLS) as pool:
            futures = {pool.submit(_pitch_one, client, s): s for s in hooks}
            done_count = 0
            for future in as_completed(futures):
                done_count += 1
                card, cost = future.result()
                total_cost += cost
                if card is None:
                    abstained += 1
                else:
                    total_claims_verified += len(card.verified_claims)
                    total_claims_rejected += len(card.rejected_claims)
                    cards.append(card)
                yield BoardProgress("pitching", done_count, len(hooks))

    cards.sort(key=lambda c: (-c.relevance, c.article_id))

    abstain_reason = None
    closest_miss = None
    if not cards:
        abstain_reason = (
            f"No genuine hooks in {articles_after_dedupe} articles today "
            f"for {client.name}. Next scan recommended in a few hours."
        )
        # Surface the single highest-scoring article among today's abstains,
        # with the model's own scoring rationale -- never a pitch (it never
        # went through draft_pitch/resolve_claims, so there's nothing to
        # cite). Ties broken by article_id for the same determinism reason
        # cards.sort() is. Only articles with a valid verdict are eligible;
        # a validation-failure abstain (verdict is None) has no relevance
        # score to rank by.
        ranked = sorted(
            (s for s in scored if s.verdict is not None),
            key=lambda s: (-s.verdict.relevance, s.article.article_id),
        )
        if ranked:
            top = ranked[0]
            closest_miss = ClosestMiss(
                article_id=top.article.article_id,
                title=top.article.title,
                url=top.article.url,
                relevance=top.verdict.relevance,
                rationale=top.verdict.rationale,
            )

    board = HookBoard(
        client_id=client.client_id,
        generated_at=config.now(),
        articles_fetched=articles_fetched,
        articles_after_dedupe=articles_after_dedupe,
        articles_scored=articles_scored,
        abstained=abstained,
        claims_verified=total_claims_verified,
        claims_rejected=total_claims_rejected,
        cost_usd=round(total_cost, 6),
        cards=cards,
        abstain_reason=abstain_reason,
        closest_miss=closest_miss,
    )
    yield BoardProgress("done", articles_scored, articles_scored, board=board)


def build_hook_board(client: ClientProfile, articles: list[RawArticle] | None = None) -> HookBoard:
    """Non-streaming convenience wrapper: run the streaming pipeline to
    completion and return only the final board. Used by evals/run_eval.py,
    the test suite, and anywhere else that doesn't need incremental
    progress."""
    board = None
    for progress in build_hook_board_streaming(client, articles):
        if progress.stage == "done":
            board = progress.board
    assert board is not None
    return board
