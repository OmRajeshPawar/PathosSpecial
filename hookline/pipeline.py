"""fetch -> dedupe -> segment -> score -> abstain -> pitch -> resolve -> rank

The single function most of the app calls. Deterministic given deterministic
inputs: temperature 0 everywhere, frozen clock in replay, and cards are
sorted by (-relevance, article_id) so equal scores never swap order between
runs (dict/list iteration order is otherwise not guaranteed stable enough to
promise byte-identical output).
"""

from __future__ import annotations

from . import config
from .dedupe import dedupe
from .feeds import fetch_all_feeds
from .models import ClientProfile, HookBoard, HookCard, RawArticle
from .pitch import draft_pitch
from .resolve import citation_integrity, render_pitch_body, resolve_claims
from .score import clears_threshold, score_article
from .textnorm import prepare_article_body


def _cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_price = config.PRICE_PER_1M_INPUT_USD.get(model, 0.0)
    out_price = config.PRICE_PER_1M_OUTPUT_USD.get(model, 0.0)
    return (input_tokens / 1_000_000) * in_price + (output_tokens / 1_000_000) * out_price


def build_hook_board(client: ClientProfile, articles: list[RawArticle] | None = None) -> HookBoard:
    if articles is None:
        articles = fetch_all_feeds()
    articles_fetched = len(articles)

    deduped = dedupe(articles, key=lambda a: a.content_hash)
    articles_after_dedupe = len(deduped)

    cards: list[HookCard] = []
    abstained = 0
    total_claims_verified = 0
    total_claims_rejected = 0
    total_cost = 0.0

    for article in deduped:
        canonical, segments = prepare_article_body(article.raw_body)
        if not segments:
            abstained += 1
            continue
        segments = segments[: config.MAX_SEGMENTS_PER_ARTICLE]

        verdict, in_tok, out_tok = score_article(client, article.title, segments)
        total_cost += _cost_usd(config.SCORE_MODEL, in_tok, out_tok)

        if verdict is None or not clears_threshold(verdict):
            abstained += 1
            continue

        draft, p_in_tok, p_out_tok = draft_pitch(client, article.title, segments, verdict.angle)
        total_cost += _cost_usd(config.PITCH_MODEL, p_in_tok, p_out_tok)

        if draft is None:
            # scored as a hook but the pitch draft itself failed validation
            # even after repair -- fail closed, don't show a broken card
            abstained += 1
            continue

        verified, rejected = resolve_claims(draft.claims, segments, canonical)
        total_claims_verified += len(verified)
        total_claims_rejected += len(rejected)

        pitch_body = render_pitch_body(verified)
        if not pitch_body:
            # every claim failed to resolve -- nothing left to pitch,
            # abstain rather than show an empty card with a subject line
            # and no substance
            abstained += 1
            continue

        cards.append(
            HookCard(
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
        )

    cards.sort(key=lambda c: (-c.relevance, c.article_id))

    abstain_reason = None
    if not cards:
        abstain_reason = (
            f"No genuine hooks in {articles_after_dedupe} articles today "
            f"for {client.name}. Next scan recommended in a few hours."
        )

    return HookBoard(
        client_id=client.client_id,
        generated_at=config.now(),
        articles_fetched=articles_fetched,
        articles_after_dedupe=articles_after_dedupe,
        articles_scored=articles_after_dedupe,
        abstained=abstained,
        claims_verified=total_claims_verified,
        claims_rejected=total_claims_rejected,
        cost_usd=round(total_cost, 6),
        cards=cards,
        abstain_reason=abstain_reason,
    )
