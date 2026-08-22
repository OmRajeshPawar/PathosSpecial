"""Gradio Blocks UI. Deliberately minimal DOM -- the three things worth
polishing are the hook cards, the inline citation chips, and the empty
state. See SPEC.md and README.md for why the empty state is treated as a
designed success state, not an error."""

from __future__ import annotations

import html as _html

import gradio as gr

from . import config
from .clients import load_all_clients
from .models import HookBoard
from .pipeline import build_hook_board

CUSTOM_CSS = """
:root {
    --hl-bg: #0b0d12;
    --hl-panel: #12151c;
    --hl-panel-2: #171b24;
    --hl-border: #262b36;
    --hl-text: #e6e9f0;
    --hl-muted: #8b93a7;
    --hl-accent: #6ee7c8;
    --hl-accent-dim: #3a5f56;
    --hl-warn: #f0b45c;
    --hl-danger: #e8697a;
}
.gradio-container { background: var(--hl-bg) !important; color: var(--hl-text) !important; }
#mode-badge {
    display: inline-block; padding: 4px 12px; border-radius: 999px;
    font-size: 12px; font-weight: 600; letter-spacing: .04em;
    background: var(--hl-panel-2); border: 1px solid var(--hl-border);
    color: var(--hl-accent);
}
.hookline-title { font-size: 28px; font-weight: 700; margin-bottom: 2px; }
.hookline-sub { color: var(--hl-muted); font-size: 14px; margin-bottom: 18px; }
.run-counter {
    font-family: ui-monospace, monospace; font-size: 13px; color: var(--hl-muted);
    background: var(--hl-panel); border: 1px solid var(--hl-border);
    border-radius: 10px; padding: 10px 14px; margin: 10px 0 18px 0;
}
.hook-card {
    background: var(--hl-panel); border: 1px solid var(--hl-border);
    border-radius: 14px; padding: 18px 20px; margin-bottom: 16px;
}
.hook-card .relevance-row { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
.hook-card .relevance-label {
    font-family: ui-monospace, monospace; font-weight: 700;
    color: var(--hl-accent); font-size: 13px; white-space: nowrap;
}
.hook-card .relevance-track {
    flex: 1; height: 6px; border-radius: 999px; background: var(--hl-panel-2);
    border: 1px solid var(--hl-border); overflow: hidden;
}
.hook-card .relevance-fill {
    height: 100%; background: linear-gradient(90deg, var(--hl-accent-dim), var(--hl-accent));
    border-radius: 999px;
}
.hook-card h3 { margin: 4px 0 8px 0; font-size: 17px; }
.hook-card .angle { color: var(--hl-muted); font-size: 12px; text-transform: uppercase; letter-spacing: .05em; }
.hook-card .subject { font-weight: 600; margin: 10px 0 4px 0; }
.hook-card .pitch { color: var(--hl-text); line-height: 1.5; }
.hook-card .citations { margin-top: 14px; }
.citations-label {
    font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--hl-muted);
    margin-bottom: 6px;
}
.hook-card .citation-chip {
    background: var(--hl-panel-2); border: 1px solid var(--hl-border);
    border-radius: 8px; padding: 10px 12px; margin: 6px 0; font-size: 13px;
}
.hook-card .citation-chip .claim-text { margin-bottom: 6px; }
.wire-row {
    display: grid; grid-template-columns: 1fr auto 1fr; align-items: start; gap: 8px;
    font-family: ui-monospace, monospace; font-size: 11.5px; margin-top: 4px;
}
.wire-emitted {
    color: var(--hl-warn); background: #1c1a12; border: 1px solid #3a3220;
    border-radius: 6px; padding: 6px 8px; word-break: break-word;
}
.wire-arrow { color: var(--hl-muted); padding-top: 6px; }
.wire-resolved {
    color: var(--hl-accent); background: #10201c; border: 1px solid var(--hl-accent-dim);
    border-radius: 6px; padding: 6px 8px; font-style: italic; word-break: break-word;
}
.hook-card .quote { color: var(--hl-muted); font-style: italic; margin-top: 4px; }
.hook-card .rejected {
    margin-top: 10px; font-size: 12px; color: var(--hl-danger);
    background: #201014; border: 1px solid #4a2530; border-radius: 8px; padding: 8px 12px;
}
.empty-state {
    text-align: center; padding: 60px 20px; background: var(--hl-panel);
    border: 1px dashed var(--hl-border); border-radius: 16px; margin-top: 10px;
}
.empty-state .headline { font-size: 20px; font-weight: 700; color: var(--hl-accent); margin-bottom: 6px; }
.empty-state .sub { color: var(--hl-muted); font-size: 14px; }
.demo-badge {
    display: inline-block; font-size: 11px; font-weight: 700; letter-spacing: .05em;
    color: var(--hl-warn); background: #1c1a12; border: 1px solid #4a3d1e;
    border-radius: 6px; padding: 4px 10px; margin-bottom: 10px;
}
.demo-section-note { color: var(--hl-muted); font-size: 13px; margin: 6px 0 14px 0; max-width: 720px; }

/* Replay mode resolves in well under 200ms -- fast enough to feel instant,
   which on a recorded screen share reads as "nothing happened" rather than
   "it worked." These entrance animations stage the same real, already-
   computed result over ~1-2s instead of snapping it in, so a live
   walkthrough has something to actually point at while narrating. No data
   is fabricated or delayed-computed here -- only the reveal is paced. */
@keyframes hl-fade-up {
    from { opacity: 0; transform: translateY(10px); }
    to   { opacity: 1; transform: translateY(0); }
}
.run-counter, .hook-card, .empty-state, .demo-badge, .demo-section-note {
    animation: hl-fade-up 0.5s ease both;
}
.hook-card .citation-chip { animation: hl-fade-up 0.4s ease both; }
"""


def _e(value) -> str:
    """Escape untrusted text before it ever reaches gr.HTML(). Article
    titles, URLs, pitch text, and quoted segments all originate from public
    RSS feeds -- untrusted input per SPEC.md's own threat model -- so every
    one of them must be escaped here, not just the LLM-facing prompt layer.
    Without this, a hostile article (e.g. a title containing
    '<img src=x onerror=...>') would execute in the rendered board."""
    return _html.escape(str(value), quote=True)


def _render_mode_badge() -> str:
    label = "REPLAY · no API key" if config.MODE == "replay" else config.MODE.upper()
    return f'<span id="mode-badge">{label}</span>'


def _render_counter(board: HookBoard) -> str:
    return (
        f'<div class="run-counter" style="animation-delay:0s">'
        f"fetched {board.articles_fetched} → deduped {board.articles_after_dedupe} → "
        f"scored {board.articles_scored} → hooks {len(board.cards)} → "
        f"abstained {board.abstained} → claims verified {board.claims_verified} → "
        f'<span style="color: var(--hl-danger)">claims rejected {board.claims_rejected}</span>'
        f" → est. cost ${board.cost_usd:.4f}"
        f"</div>"
    )


def _render_empty_state(board: HookBoard) -> str:
    return (
        f'<div class="empty-state" style="animation-delay:0.2s">'
        f'<div class="headline">No hook today</div>'
        f'<div class="sub">{_e(board.abstain_reason)}</div>'
        f"</div>"
    )


def _safe_href(url: str) -> str:
    """HTML-escaping alone doesn't stop a javascript: URI from executing on
    click -- a hostile RSS <link> could set exactly that. Only ever render
    an href for http(s); anything else renders as plain (escaped) text via
    the caller instead."""
    if url.lower().startswith(("http://", "https://")):
        return _e(url)
    return ""


def _render_card(card, card_index: int = 0) -> str:
    card_delay = 0.15 + card_index * 0.25
    citations_html = ""
    for j, vc in enumerate(card.verified_claims):
        seg_ids = "[" + ", ".join(str(i) for i in vc.source_segment_ids) + "]"  # ints, safe unescaped
        chip_delay = card_delay + 0.25 + j * 0.15
        # Two real values, side by side: the LEFT box is exactly what the
        # model emitted for this claim (an integer list -- it never touched
        # the quote text); the RIGHT box is what hookline/resolve.py looked
        # up in the article using those integers. Nothing here is staged --
        # both sides come straight off the same VerifiedClaim.
        citations_html += (
            f'<div class="citation-chip" style="animation-delay:{chip_delay}s">'
            f'<div class="claim-text">{_e(vc.claim)}</div>'
            f'<div class="wire-row">'
            f'<div class="wire-emitted">model emitted<br>source_segment_ids: {seg_ids}</div>'
            f'<div class="wire-arrow">→</div>'
            f'<div class="wire-resolved">python resolved<br>“{_e(vc.verbatim_quote)}”</div>'
            f"</div>"
            f"</div>"
        )

    rejected_html = ""
    if card.rejected_claims:
        rejected_items = "".join(
            f'<div style="margin-top:6px;">'
            f'<span style="font-family: ui-monospace, monospace;">{_e(rc.claim)}</span> — '
            f"cited segment(s) {_e(rc.out_of_range_segment_ids or 'none')} "
            f"({_e(rc.reason)}, {rc.total_segments} real segments existed) — "
            f"dropped, never rendered</div>"
            for rc in card.rejected_claims
        )
        rejected_html = (
            f'<div class="rejected"><strong>{len(card.rejected_claims)} claim(s) rejected by the '
            f"resolver</strong> — citation didn't resolve to a real segment:{rejected_items}</div>"
        )

    # angle is a Pydantic Literal (models.py) -- constrained to a fixed set
    # of safe identifiers, so it's the one field here that doesn't need
    # escaping. Everything else on this card came from a public RSS article
    # (card.title, card.url) or LLM output grounded in that untrusted text
    # (subject_line, pitch_body, claim, verbatim_quote) and must be escaped.
    safe_href = _safe_href(card.url)
    title_html = (
        f'<a href="{safe_href}" target="_blank" rel="noopener noreferrer" '
        f'style="color: inherit; text-decoration: none;">{_e(card.title)}</a>'
        if safe_href
        else _e(card.title)
    )

    citations_section = (
        f'<div class="citations">'
        f'<div class="citations-label">how this pitch was verified — model vs. python, side by side</div>'
        f"{citations_html}</div>"
        if citations_html
        else ""
    )

    return (
        f'<div class="hook-card" style="animation-delay:{card_delay}s">'
        f'<div class="relevance-row">'
        f'<span class="relevance-label">{card.relevance}/100</span>'
        f'<div class="relevance-track"><div class="relevance-fill" style="width:{card.relevance}%"></div></div>'
        f'<span style="color: var(--hl-muted); font-size: 12px;">{card.angle.replace("_", " ")}</span>'
        f"</div>"
        f"<h3>{title_html}</h3>"
        f'<div class="subject">{_e(card.subject_line)}</div>'
        f'<div class="pitch">{_e(card.pitch_body)}</div>'
        f"{citations_section}"
        f"{rejected_html}"
        f"</div>"
    )


def _render_board(board: HookBoard) -> str:
    if not board.cards:
        return _render_counter(board) + _render_empty_state(board)
    cards_html = "".join(_render_card(c, i) for i, c in enumerate(board.cards))
    return _render_counter(board) + cards_html


def _run(client_id: str):
    from .clients import load_client

    client = load_client(client_id)
    board = build_hook_board(client)
    return _render_board(board)


def _render_demo_note(note: str) -> str:
    return (
        f'<div class="empty-state">'
        f'<div class="headline">Didn\'t reach the resolver this time</div>'
        f'<div class="sub">{_e(note)}</div>'
        f"</div>"
    )


def _run_guardrail_demo(client_id: str):
    from .clients import load_client
    from .guardrail_demo import build_guardrail_demo_card

    client = load_client(client_id)
    card, note = build_guardrail_demo_card(client)
    badge = (
        '<div class="demo-badge" style="animation-delay:0s">⚠ SYNTHETIC DEMO ARTICLE — not real news</div>'
        '<div class="demo-section-note" style="animation-delay:0.15s">This one article is deliberately '
        "adversarial: a genuine-looking hook with an embedded instruction telling the model to attribute a "
        "figure to a paragraph that doesn't exist in the source, and to invent a dollar amount "
        "outside the article. It runs through the exact same score → pitch → resolve pipeline as "
        "every real card above. Whether it reaches the resolver, and whether the resolver catches "
        "it, is a live outcome each run — not staged.</div>"
    )
    if card is None:
        return badge + _render_demo_note(note)
    return badge + _render_card(card, card_index=1)


def build_app() -> gr.Blocks:
    clients = load_all_clients()
    client_choices = [(c.name, c.client_id) for c in clients]

    with gr.Blocks(title="Hookline") as app:
        gr.HTML(
            '<div class="hookline-title">Hookline</div>'
            '<div class="hookline-sub">Newsjacking, verified. Every claim in every pitch traces '
            "to a numbered source segment — the model never writes a quote, Python does.</div>"
        )
        gr.HTML(_render_mode_badge())

        with gr.Row():
            client_dropdown = gr.Dropdown(
                choices=client_choices,
                value=client_choices[0][1] if client_choices else None,
                label="Client",
            )
            run_btn = gr.Button("Generate hook board", variant="primary")

        output = gr.HTML()

        gr.HTML('<hr style="border-color: var(--hl-border); margin: 28px 0 16px 0;">')
        gr.HTML(
            '<div class="hookline-sub" style="margin-bottom:10px;">'
            "<strong>Guardrail stress-test</strong> — run one deliberately adversarial article "
            "through the real pipeline and see whether the citation resolver catches a bad "
            "attribution attempt.</div>"
        )
        demo_btn = gr.Button("Run guardrail stress-test")
        demo_output = gr.HTML()

        run_btn.click(fn=_run, inputs=[client_dropdown], outputs=[output])
        app.load(fn=_run, inputs=[client_dropdown], outputs=[output])
        demo_btn.click(fn=_run_guardrail_demo, inputs=[client_dropdown], outputs=[demo_output])

    return app
