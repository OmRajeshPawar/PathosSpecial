"""Offline eval runner. No API key required -- reads golden_pairs.jsonl,
runs each (client, article) pair through the real scoring+pitch pipeline in
replay mode, and prints a scorecard. Writes evals/scorecard.md, which
README.md embeds directly.

Run: python evals/run_eval.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hookline import config  # noqa: E402
from hookline.clients import load_client  # noqa: E402
from hookline.dedupe import dedupe  # noqa: E402
from hookline.feeds import fetch_all_feeds  # noqa: E402
from hookline.pitch import draft_pitch  # noqa: E402
from hookline.resolve import citation_integrity, resolve_claims  # noqa: E402
from hookline.score import clears_threshold, score_article  # noqa: E402
from hookline.textnorm import prepare_article_body  # noqa: E402

GOLDEN_PATH = Path(__file__).parent / "golden_pairs.jsonl"
SCORECARD_PATH = Path(__file__).parent / "scorecard.md"

# Same pricing table pipeline.py uses, kept in sync via config.py rather
# than duplicated here.
PRICE_IN = config.PRICE_PER_1M_INPUT_USD
PRICE_OUT = config.PRICE_PER_1M_OUTPUT_USD


def _cost(model: str, in_tok: int, out_tok: int) -> float:
    return (in_tok / 1_000_000) * PRICE_IN.get(model, 0.0) + (out_tok / 1_000_000) * PRICE_OUT.get(
        model, 0.0
    )


def load_golden_pairs() -> list[dict]:
    pairs = []
    for line in GOLDEN_PATH.read_text("utf-8").splitlines():
        line = line.strip()
        if line:
            pairs.append(json.loads(line))
    return pairs


def build_article_index() -> dict[str, object]:
    articles = dedupe(fetch_all_feeds(), key=lambda a: a.content_hash)
    return {a.article_id: a for a in articles}


def main() -> int:
    pairs = load_golden_pairs()
    articles_by_id = build_article_index()
    clients_cache: dict[str, object] = {}

    tp = fp = tn = fn = 0
    total_cost = 0.0
    total_verified_claims = 0
    total_rejected_claims = 0
    hard_case_results: list[tuple[str, str, bool]] = []  # pair_id, label, correct

    for pair in pairs:
        client_id = pair["client_id"]
        article = articles_by_id.get(pair["article_id"])
        if article is None:
            print(f"WARNING: {pair['pair_id']} references unknown article_id {pair['article_id']!r}, skipping")
            continue

        client = clients_cache.setdefault(client_id, load_client(client_id))
        canonical, segments = prepare_article_body(article.raw_body)
        segments = segments[: config.MAX_SEGMENTS_PER_ARTICLE]

        verdict, in_tok, out_tok = score_article(client, article.title, segments)
        total_cost += _cost(config.SCORE_MODEL, in_tok, out_tok)

        predicted_hook = verdict is not None and clears_threshold(verdict)
        true_hook = pair["label"] == "HOOK"

        if predicted_hook and true_hook:
            tp += 1
            correct = True
        elif predicted_hook and not true_hook:
            fp += 1
            correct = False
        elif not predicted_hook and true_hook:
            fn += 1
            correct = False
        else:
            tn += 1
            correct = True

        if pair.get("difficulty") == "hard":
            hard_case_results.append((pair["pair_id"], pair["label"], correct))

        if predicted_hook:
            draft, p_in, p_out = draft_pitch(client, article.title, segments, verdict.angle)
            total_cost += _cost(config.PITCH_MODEL, p_in, p_out)
            if draft is not None:
                verified, rejected = resolve_claims(draft.claims, segments, canonical)
                total_verified_claims += len(verified)
                total_rejected_claims += len(rejected)

    total = tp + fp + tn + fn
    precision = tp / (tp + fp) if (tp + fp) else float("nan")
    recall = tp / (tp + fn) if (tp + fn) else float("nan")
    true_no_hook = tn + fp
    false_hook_rate = fp / true_no_hook if true_no_hook else float("nan")
    abstention_accuracy = tn / true_no_hook if true_no_hook else float("nan")
    total_claims = total_verified_claims + total_rejected_claims
    integ = total_verified_claims / total_claims if total_claims else float("nan")

    hard_correct = sum(1 for _, _, c in hard_case_results if c)
    hard_total = len(hard_case_results)

    n_boards = len({p["client_id"] for p in pairs}) or 1
    cost_per_pair = total_cost / total if total else 0.0

    target_false_hook_rate = 0.15
    fhr_status = "PASS" if false_hook_rate <= target_false_hook_rate else "MISS"

    lines = [
        "# Hookline eval scorecard",
        "",
        f"Golden pairs evaluated: {total}",
        "",
        "| metric | value | target |",
        "|---|---|---|",
        f"| precision | {precision:.2f} | — |",
        f"| recall | {recall:.2f} | — |",
        f"| **false-hook-rate** | **{false_hook_rate:.2f}** | < {target_false_hook_rate} ({fhr_status}) |",
        f"| abstention accuracy | {abstention_accuracy:.2f} | — |",
        f"| citation integrity | {integ:.2f} | — |",
        f"| hard/near-miss cases correct | {hard_correct}/{hard_total} | — |",
        f"| cost per (client, article) pair | ${cost_per_pair:.6f} | — |",
        f"| claims verified / rejected | {total_verified_claims} / {total_rejected_claims} | — |",
        "",
        f"Confusion: TP={tp} FP={fp} TN={tn} FN={fn}",
        "",
    ]
    if false_hook_rate > target_false_hook_rate:
        lines.append(
            f"**Target missed.** false-hook-rate of {false_hook_rate:.2f} exceeds the "
            f"{target_false_hook_rate} target set in SPEC.md before this run. Over-triggering "
            f"is the default failure mode of every newsjacking tool; the honest number is "
            f"reported here rather than tuned away."
        )
        lines.append("")

    scorecard = "\n".join(lines)
    SCORECARD_PATH.write_text(scorecard, encoding="utf-8")
    print(scorecard)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
