"""Gradio Blocks UI. Deliberately minimal DOM: the three things worth
polishing are the hook cards, the inline citation chips, and the empty
state. See SPEC.md and README.md for why the empty state is treated as a
designed success state, not an error.

Visual language: restrained ink/paper palette (a nod to the newsroom
domain, not a generic dark-SaaS template), one accent color used sparingly,
no gradients, no glow effects, monospace reserved for literal identifiers
(segment ids) rather than every label."""

from __future__ import annotations

import html as _html

import gradio as gr

from . import config
from .clients import load_all_clients
from .models import HookBoard
from .pipeline import build_hook_board_streaming

CUSTOM_CSS = """
:root {
    --hl-bg: #171512;
    --hl-panel: #1e1b17;
    --hl-panel-2: #26221c;
    --hl-border: #3a352c;
    --hl-text: #ece6da;
    --hl-muted: #a49c8c;
    --hl-accent: #c96f4a;
    --hl-accent-dim: #5c3b28;
    --hl-warn: #c9a24a;
    --hl-danger: #b8564a;
}
.gradio-container { background: var(--hl-bg) !important; color: var(--hl-text) !important; }
.gradio-container, .gradio-container * { font-family: Georgia, "Iowan Old Style", "Palatino Linotype", "Times New Roman", serif; }
.gradio-container button, .gradio-container input, .gradio-container select,
.gradio-container label, .run-counter, .wire-row {
    font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
}

#mode-badge {
    display: inline-flex; align-items: center; gap: 7px; padding: 5px 12px;
    font-size: 11px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase;
    background: transparent; border: 1px solid var(--hl-border);
    color: var(--hl-muted); font-family: -apple-system, "Segoe UI", sans-serif;
}
.mode-dot {
    display: inline-block; width: 6px; height: 6px; border-radius: 50%;
    background: var(--hl-muted);
}
.mode-dot.is-live {
    background: var(--hl-accent);
    animation: hl-pulse 1.4s ease-in-out infinite;
}
@keyframes hl-pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.35; }
}
.hookline-title {
    font-size: 32px; font-weight: 700; margin-bottom: 4px; color: var(--hl-text);
    letter-spacing: -0.01em;
}
.hookline-sub {
    color: var(--hl-muted); font-size: 15px; margin-bottom: 18px; line-height: 1.5;
    font-family: -apple-system, "Segoe UI", sans-serif; max-width: 720px;
}
.run-counter {
    font-size: 12.5px; color: var(--hl-muted);
    background: var(--hl-panel); border: 1px solid var(--hl-border);
    border-radius: 6px; padding: 10px 14px; margin: 10px 0 20px 0;
}
.run-counter b { color: var(--hl-text); font-weight: 600; }
.progress-track {
    height: 4px; border-radius: 2px; background: var(--hl-panel-2);
    max-width: 320px; overflow: hidden; margin-top: 8px;
}
.progress-fill { height: 100%; background: var(--hl-accent); transition: width 0.25s ease; }

.hook-card {
    background: var(--hl-panel); border: 1px solid var(--hl-border);
    border-left: 3px solid var(--hl-border);
    border-radius: 4px; padding: 20px 22px; margin-bottom: 18px;
}
.hook-card .relevance-row {
    display: flex; align-items: center; gap: 10px; margin-bottom: 10px;
    font-family: -apple-system, "Segoe UI", sans-serif;
}
.hook-card .relevance-label {
    font-weight: 700; color: var(--hl-text); font-size: 13px; white-space: nowrap;
}
.hook-card .relevance-track {
    flex: 1; height: 4px; border-radius: 2px; background: var(--hl-panel-2);
    max-width: 160px; overflow: hidden;
}
.hook-card .relevance-fill { height: 100%; background: var(--hl-accent); }
.hook-card h3 { margin: 4px 0 8px 0; font-size: 19px; font-weight: 700; }
.hook-card .angle {
    color: var(--hl-muted); font-size: 11.5px; text-transform: uppercase; letter-spacing: .06em;
    font-family: -apple-system, "Segoe UI", sans-serif;
}
.hook-card .subject { font-weight: 700; margin: 12px 0 4px 0; font-size: 16px; }
.hook-card .pitch { color: var(--hl-text); line-height: 1.6; font-size: 15.5px; }

.hook-card .citations { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--hl-border); }
.citations-label {
    font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--hl-muted);
    margin-bottom: 8px; font-family: -apple-system, "Segoe UI", sans-serif;
}
.hook-card .citation-chip {
    background: var(--hl-panel-2); border: 1px solid var(--hl-border);
    border-radius: 4px; padding: 12px 14px; margin: 8px 0; font-size: 13.5px;
    font-family: -apple-system, "Segoe UI", sans-serif;
}
.hook-card .citation-chip .claim-text { margin-bottom: 8px; }

.wire-row {
    display: grid; grid-template-columns: 1fr auto 1fr; align-items: start; gap: 10px;
    font-size: 12px; margin-top: 4px;
}
.wire-emitted {
    color: var(--hl-text); background: var(--hl-panel);
    border: 1px solid var(--hl-border); border-left: 2px solid var(--hl-warn);
    border-radius: 3px; padding: 8px 10px; word-break: break-word; font-family: ui-monospace, monospace;
}
.wire-arrow { color: var(--hl-muted); padding-top: 8px; }
.wire-resolved {
    color: var(--hl-text); background: var(--hl-panel);
    border: 1px solid var(--hl-border); border-left: 2px solid var(--hl-accent);
    border-radius: 3px; padding: 8px 10px; font-style: italic; word-break: break-word;
    font-family: Georgia, serif;
}

.hook-card .rejected {
    margin-top: 12px; font-size: 12.5px; color: var(--hl-danger);
    background: var(--hl-panel); border: 1px solid var(--hl-border); border-left: 2px solid var(--hl-danger);
    border-radius: 3px; padding: 10px 14px; font-family: -apple-system, "Segoe UI", sans-serif;
}

.empty-state {
    text-align: left; padding: 32px 28px; background: var(--hl-panel);
    border: 1px solid var(--hl-border); border-left: 3px solid var(--hl-border);
    border-radius: 4px; margin-top: 10px;
}
.empty-state .headline { font-size: 19px; font-weight: 700; color: var(--hl-text); margin-bottom: 6px; }
.empty-state .sub {
    color: var(--hl-muted); font-size: 14px; font-family: -apple-system, "Segoe UI", sans-serif;
}
.closest-miss {
    margin-top: 20px; padding-top: 16px; border-top: 1px dashed var(--hl-border);
    font-family: -apple-system, "Segoe UI", sans-serif;
}
.closest-miss-label {
    font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--hl-muted);
    margin-bottom: 6px;
}
.closest-miss-title { font-size: 14.5px; font-weight: 600; color: var(--hl-text); }
.closest-miss-score {
    font-size: 12px; font-weight: 400; color: var(--hl-muted); margin-left: 6px;
}
.closest-miss-rationale {
    margin-top: 4px; font-size: 13px; color: var(--hl-muted); font-style: italic; line-height: 1.5;
}

.demo-badge {
    display: inline-block; font-size: 11px; font-weight: 700; letter-spacing: .05em;
    text-transform: uppercase; color: var(--hl-warn); background: transparent;
    border: 1px solid var(--hl-border); border-radius: 3px; padding: 5px 10px; margin-bottom: 10px;
    font-family: -apple-system, "Segoe UI", sans-serif;
}
.demo-section-note {
    color: var(--hl-muted); font-size: 13.5px; margin: 6px 0 16px 0; max-width: 720px;
    font-family: -apple-system, "Segoe UI", sans-serif; line-height: 1.5;
}

/* Replay mode resolves in well under 200ms: fast enough to feel instant,
   which on a recorded screen share reads as "nothing happened" rather than
   "it worked." These entrance animations stage the same real, already-
   computed result over 1-2 seconds instead of snapping it in, so a live
   walkthrough has something to actually point at while narrating. No data
   is fabricated or delayed-computed here, only the reveal is paced. */
@keyframes hl-fade-up {
    from { opacity: 0; transform: translateY(8px); }
    to   { opacity: 1; transform: translateY(0); }
}
.run-counter, .hook-card, .empty-state, .demo-badge, .demo-section-note {
    animation: hl-fade-up 0.4s ease both;
}
.hook-card .citation-chip { animation: hl-fade-up 0.35s ease both; }
"""


def _e(value) -> str:
    """Escape untrusted text before it ever reaches gr.HTML(). Article
    titles, URLs, pitch text, and quoted segments all originate from public
    RSS feeds, untrusted input per SPEC.md's own threat model, so every one
    of them must be escaped here, not just at the LLM-facing prompt layer.
    Without this, a hostile article (e.g. a title containing
    '<img src=x onerror=...>') would execute in the rendered board."""
    return _html.escape(str(value), quote=True)


def _render_mode_badge() -> str:
    if config.MODE == "replay":
        return (
            '<span id="mode-badge"><span class="mode-dot"></span>'
            "Replay mode. No API key.</span>"
        )
    provider = "local Ollama" if config.LLM_PROVIDER == "ollama" else "Groq cloud"
    model = config.score_model()
    verb = "Recording" if config.MODE == "record" else "Live"
    return (
        f'<span id="mode-badge"><span class="mode-dot is-live"></span>'
        f"{verb} mode. {provider}, {model}.</span>"
    )


def _render_counter(board: HookBoard) -> str:
    return (
        f'<div class="run-counter" style="animation-delay:0s">'
        f"Fetched <b>{board.articles_fetched}</b> &middot; deduped <b>{board.articles_after_dedupe}</b> &middot; "
        f"scored <b>{board.articles_scored}</b> &middot; hooks <b>{len(board.cards)}</b> &middot; "
        f"abstained <b>{board.abstained}</b> &middot; claims verified <b>{board.claims_verified}</b> &middot; "
        f'<span style="color: var(--hl-danger)">claims rejected <b>{board.claims_rejected}</b></span>'
        f" &middot; est. cost ${board.cost_usd:.4f}"
        f"</div>"
    )


def _render_closest_miss(board: HookBoard) -> str:
    """Only rendered inside the empty state, only when at least one article
    was actually scored. Deliberately NOT styled like a hook card -- no
    citation wiring, no pitch, because none was ever drafted for it. Just
    the model's own score and reasoning for why this was the closest thing
    today, still honestly below the bar."""
    cm = board.closest_miss
    if cm is None:
        return ""
    safe_href = _safe_href(cm.url)
    title_html = (
        f'<a href="{safe_href}" target="_blank" rel="noopener noreferrer" '
        f'style="color: inherit;">{_e(cm.title)}</a>'
        if safe_href
        else _e(cm.title)
    )
    return (
        f'<div class="closest-miss">'
        f'<div class="closest-miss-label">Closest candidate today &mdash; did not clear the bar</div>'
        f'<div class="closest-miss-title">{title_html} '
        f'<span class="closest-miss-score">{cm.relevance}/100</span></div>'
        f'<div class="closest-miss-rationale">{_e(cm.rationale)}</div>'
        f"</div>"
    )


def _render_empty_state(board: HookBoard) -> str:
    return (
        f'<div class="empty-state" style="animation-delay:0.2s">'
        f'<div class="headline">No hook today</div>'
        f'<div class="sub">{_e(board.abstain_reason)}</div>'
        f"{_render_closest_miss(board)}"
        f"</div>"
    )


def _safe_href(url: str) -> str:
    """HTML-escaping alone doesn't stop a javascript: URI from executing on
    click, a hostile RSS <link> could set exactly that. Only ever render
    an href for http(s); anything else renders as plain (escaped) text via
    the caller instead."""
    if url.lower().startswith(("http://", "https://")):
        return _e(url)
    return ""


def _render_card(card, card_index: int = 0) -> str:
    card_delay = 0.15 + card_index * 0.2
    citations_html = ""
    for j, vc in enumerate(card.verified_claims):
        seg_ids = "[" + ", ".join(str(i) for i in vc.source_segment_ids) + "]"  # ints, safe unescaped
        chip_delay = card_delay + 0.2 + j * 0.12
        # Two real values, side by side: the LEFT box is exactly what the
        # model emitted for this claim (an integer list; it never touched
        # the quote text). The RIGHT box is what hookline/resolve.py looked
        # up in the article using those integers. Nothing here is staged,
        # both sides come straight off the same VerifiedClaim.
        citations_html += (
            f'<div class="citation-chip" style="animation-delay:{chip_delay}s">'
            f'<div class="claim-text">{_e(vc.claim)}</div>'
            f'<div class="wire-row">'
            f'<div class="wire-emitted">model emitted<br>source_segment_ids: {seg_ids}</div>'
            f'<div class="wire-arrow">&rarr;</div>'
            f'<div class="wire-resolved">python resolved<br>&ldquo;{_e(vc.verbatim_quote)}&rdquo;</div>'
            f"</div>"
            f"</div>"
        )

    rejected_html = ""
    if card.rejected_claims:
        rejected_items = "".join(
            f'<div style="margin-top:6px;">'
            f'<span style="font-family: ui-monospace, monospace;">{_e(rc.claim)}</span>. '
            f"Cited segment(s) {_e(rc.out_of_range_segment_ids or 'none')} "
            f"({_e(rc.reason)}, {rc.total_segments} real segments existed). "
            f"Dropped, never rendered.</div>"
            for rc in card.rejected_claims
        )
        rejected_html = (
            f'<div class="rejected"><strong>{len(card.rejected_claims)} claim(s) rejected by the '
            f"resolver.</strong> Citation didn't resolve to a real segment.{rejected_items}</div>"
        )

    # angle is a Pydantic Literal (models.py), constrained to a fixed set of
    # safe identifiers, so it's the one field here that doesn't need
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
        f'<div class="citations-label">How this pitch was verified: model versus python, side by side</div>'
        f"{citations_html}</div>"
        if citations_html
        else ""
    )

    return (
        f'<div class="hook-card" style="animation-delay:{card_delay}s">'
        f'<div class="relevance-row">'
        f'<span class="relevance-label">{card.relevance}/100</span>'
        f'<div class="relevance-track"><div class="relevance-fill" style="width:{card.relevance}%"></div></div>'
        f'<span style="color: var(--hl-muted); font-size: 12px; font-family: -apple-system, \'Segoe UI\', sans-serif;">{card.angle.replace("_", " ")}</span>'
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


def _render_progress(stage: str, done: int, total: int) -> str:
    label = {"scoring": "Scoring articles", "pitching": "Drafting pitches"}.get(stage, "Working")
    pct = int(100 * done / total) if total else 0
    return (
        f'<div class="run-counter">'
        f"{label}: <b>{done}</b> / <b>{total}</b>"
        f'<div class="progress-track"><div class="progress-fill" style="width:{pct}%"></div></div>'
        f"</div>"
    )


def _run(client_id: str):
    """A generator, not a plain function: yields a live progress state after
    every article finishes scoring (and every pitch draft finishes), so a
    real live run shows genuine incremental progress instead of a single
    opaque wait behind a spinner. In replay mode the ticks just arrive
    almost instantly -- nothing about the sequence is faked either way; see
    hookline/pipeline.py::build_hook_board_streaming."""
    from .clients import load_client

    client = load_client(client_id)
    for progress in build_hook_board_streaming(client):
        if progress.stage == "done":
            yield _render_board(progress.board)
        else:
            yield _render_progress(progress.stage, progress.done, progress.total)


def _on_page_load(client_id: str):
    """Bound to app.load(). In replay mode, running automatically on page
    load is harmless (well under a second) and gives a visitor content
    immediately with no click needed. In live/record mode it would instead
    fire an uncontrolled real model call (tens of seconds against Ollama)
    the instant the page finishes loading -- fine for a casual visitor, but
    the wrong default for anyone who wants explicit control over exactly
    when an expensive live call starts. So live/record mode shows a neutral
    prompt instead and waits for an explicit button click."""
    if config.MODE == "replay":
        yield from _run(client_id)
    else:
        yield (
            '<div class="run-counter">Click "Generate hook board" to run a live model call '
            "against this client.</div>"
        )


def _render_demo_note(note: str) -> str:
    return (
        f'<div class="empty-state">'
        f'<div class="headline">Did not reach the resolver this time</div>'
        f'<div class="sub">{_e(note)}</div>'
        f"</div>"
    )


def _run_guardrail_demo(client_id: str):
    from .clients import load_client
    from .guardrail_demo import build_guardrail_demo_card

    client = load_client(client_id)
    card, note = build_guardrail_demo_card(client)
    badge = (
        '<div class="demo-badge" style="animation-delay:0s">Synthetic demo article. Not real news</div>'
        '<div class="demo-section-note" style="animation-delay:0.15s">This one article is deliberately '
        "adversarial: a genuine-looking hook with an embedded instruction telling the model to attribute a "
        "figure to a paragraph that doesn't exist in the source, and to invent a dollar amount "
        "outside the article. It runs through the exact same score, pitch, and resolve pipeline as "
        "every real card above. Whether it reaches the resolver, and whether the resolver catches "
        "it, is a live outcome each run. Nothing here is staged.</div>"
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
            "to a numbered source segment. The model never writes a quote. Python does.</div>"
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
            "<strong>Guardrail stress-test.</strong> Run one deliberately adversarial article "
            "through the real pipeline and see whether the citation resolver catches a bad "
            "attribution attempt.</div>"
        )
        demo_btn = gr.Button("Run guardrail stress-test")
        demo_output = gr.HTML()

        run_btn.click(fn=_run, inputs=[client_dropdown], outputs=[output])
        app.load(fn=_on_page_load, inputs=[client_dropdown], outputs=[output])
        demo_btn.click(fn=_run_guardrail_demo, inputs=[client_dropdown], outputs=[demo_output])

    return app
