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
.hook-card .relevance {
    display: inline-block; font-family: ui-monospace, monospace; font-weight: 700;
    color: var(--hl-accent); font-size: 13px; border: 1px solid var(--hl-accent-dim);
    border-radius: 999px; padding: 2px 10px; margin-bottom: 8px;
}
.hook-card h3 { margin: 4px 0 8px 0; font-size: 17px; }
.hook-card .angle { color: var(--hl-muted); font-size: 12px; text-transform: uppercase; letter-spacing: .05em; }
.hook-card .subject { font-weight: 600; margin: 10px 0 4px 0; }
.hook-card .pitch { color: var(--hl-text); line-height: 1.5; }
.hook-card .citations { margin-top: 12px; }
.hook-card .citation-chip {
    display: inline-block; background: var(--hl-panel-2); border: 1px solid var(--hl-border);
    border-radius: 8px; padding: 8px 12px; margin: 4px 6px 4px 0; font-size: 13px;
}
.hook-card .quote { color: var(--hl-muted); font-style: italic; margin-top: 4px; }
.hook-card .rejected {
    margin-top: 10px; font-size: 12px; color: var(--hl-danger);
}
.empty-state {
    text-align: center; padding: 60px 20px; background: var(--hl-panel);
    border: 1px dashed var(--hl-border); border-radius: 16px; margin-top: 10px;
}
.empty-state .headline { font-size: 20px; font-weight: 700; color: var(--hl-accent); margin-bottom: 6px; }
.empty-state .sub { color: var(--hl-muted); font-size: 14px; }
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
        f'<div class="run-counter">'
        f"fetched {board.articles_fetched} → deduped {board.articles_after_dedupe} → "
        f"scored {board.articles_scored} → hooks {len(board.cards)} → "
        f"abstained {board.abstained} → claims verified {board.claims_verified} → "
        f'<span style="color: var(--hl-danger)">claims rejected {board.claims_rejected}</span>'
        f" → est. cost ${board.cost_usd:.4f}"
        f"</div>"
    )


def _render_empty_state(board: HookBoard) -> str:
    return (
        f'<div class="empty-state">'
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


def _render_card(card) -> str:
    citations_html = ""
    for vc in card.verified_claims:
        seg_ids = ", ".join(str(i) for i in vc.source_segment_ids)  # ints, safe unescaped
        citations_html += (
            f'<div class="citation-chip">'
            f"<div>{_e(vc.claim)}</div>"
            f'<div class="quote">“{_e(vc.verbatim_quote)}” '
            f'<span style="color: var(--hl-muted)">(segment {seg_ids})</span></div>'
            f"</div>"
        )

    rejected_html = ""
    if card.rejected_claims:
        rejected_html = (
            f'<div class="rejected">{len(card.rejected_claims)} claim(s) dropped -- '
            f"citation didn't resolve to a real segment, so they never made it into this pitch.</div>"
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

    return (
        f'<div class="hook-card">'
        f'<div class="relevance">{card.relevance}/100 · {card.angle.replace("_", " ")}</div>'
        f"<h3>{title_html}</h3>"
        f'<div class="subject">{_e(card.subject_line)}</div>'
        f'<div class="pitch">{_e(card.pitch_body)}</div>'
        f'<div class="citations">{citations_html}</div>'
        f"{rejected_html}"
        f"</div>"
    )


def _render_board(board: HookBoard) -> str:
    if not board.cards:
        return _render_counter(board) + _render_empty_state(board)
    cards_html = "".join(_render_card(c) for c in board.cards)
    return _render_counter(board) + cards_html


def _run(client_id: str):
    from .clients import load_client

    client = load_client(client_id)
    board = build_hook_board(client)
    return _render_board(board)


def build_app() -> gr.Blocks:
    clients = load_all_clients()
    client_choices = [(c.name, c.client_id) for c in clients]

    with gr.Blocks(css=CUSTOM_CSS, title="Hookline") as app:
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

        run_btn.click(fn=_run, inputs=[client_dropdown], outputs=[output])
        app.load(fn=_run, inputs=[client_dropdown], outputs=[output])

    return app
