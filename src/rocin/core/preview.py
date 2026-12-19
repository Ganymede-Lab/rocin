"""Live Markdown & Inline Ledger Preview renderer (read-only right-hand preview pane)."""

from __future__ import annotations

import re

from rocin.core.frontmatter import split_frontmatter
from rocin.core.ledger import (
    LEDGER_BLOCK_RE,
    LedgerResult,
    LedgerSyntaxError,
    run_ledger_query,
)
from rocin.core.workspace import Note, Workspace


def _escape_md_cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").strip()


def format_result_markdown(result: LedgerResult) -> str:
    """Format a LedgerResult as a clean GFM Markdown table or bullet list."""
    if not result.rows:
        return "*(No matching notes)*"

    if result.mode == "LIST":
        lines = []
        for row in result.rows:
            val = (row.values[0] if row.values else row.note.title).strip()
            lines.append(f"- **{val}** — `{row.note.rel_path}`")
        return "\n".join(lines)

    headers = [_escape_md_cell(col.label) for col in result.columns]
    header_row = "| " + " | ".join(headers) + " |"
    sep_row = "| " + " | ".join("---" for _ in headers) + " |"
    body_rows = [
        "| " + " | ".join(_escape_md_cell(v) for v in row.values) + " |"
        for row in result.rows
    ]
    return "\n".join([header_row, sep_row, *body_rows])


def render_preview_markdown(
    workspace: Workspace,
    raw_markdown: str,
    context_note: Note | None = None,
) -> str:
    """Render clean Markdown prose with embedded ```ledger blocks evaluated inline as live tables."""
    _, body = split_frontmatter(raw_markdown)
    prose = body.lstrip("\n")

    def _eval_block(match: re.Match[str]) -> str:
        query = match.group(1).strip()
        if not query:
            return ""
        try:
            res = run_ledger_query(workspace, query, context_note=context_note)
        except LedgerSyntaxError as exc:
            return f"> **Ledger syntax error:** `{exc}`"
        return format_result_markdown(res)

    rendered = LEDGER_BLOCK_RE.sub(_eval_block, prose)
    return rendered.strip() or "*Empty document*"
