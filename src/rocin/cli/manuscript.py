"""Scribe CLI snapshot, manuscript compile, stats, and Ledger query commands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rocin.cli.common import _find_matching_notes, _resolve_workspace
from rocin.core import (
    LedgerSyntaxError,
    compile_manuscript,
    create_snapshot,
    extract_ledger_blocks_with_titles,
    format_result_json,
    format_result_text,
    list_snapshots,
    run_ledger_query,
)
from rocin.core.frontmatter import sanitize_terminal_text
from rocin.core.stats import compute_workspace_stats, format_stats_json, format_stats_text


def cmd_snapshot(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    matches = _find_matching_notes(ws, args.query)
    if not matches:
        print(f"No notes matching '{args.query}'.", file=sys.stderr)
        sys.exit(1)
    target = matches[0]
    snap = create_snapshot(ws, target.path, label=args.label or "")
    print(f"Snapshot created: {snap.path}")


def cmd_snapshots(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    matches = _find_matching_notes(ws, args.query)
    if not matches:
        print(f"No notes matching '{args.query}'.", file=sys.stderr)
        sys.exit(1)
    target = matches[0]
    snaps = list_snapshots(ws, target.path)
    if not snaps:
        print(f"No snapshots for '{sanitize_terminal_text(target.title)}'.")
        return
    for snap in snaps:
        print(
            f"{sanitize_terminal_text(snap.display_name)}  ({snap.size} bytes)  "
            f"-> {sanitize_terminal_text(snap.path.name)}"
        )


def cmd_compile(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    out = Path(args.output) if args.output else None
    try:
        result = compile_manuscript(
            ws,
            fmt=args.format,
            output_path=out,
            title=args.title,
            author=args.author or "",
        )
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    print(f"Compiled to {result}")


def cmd_stats(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    stats = compute_workspace_stats(ws)
    if args.as_json:
        print(format_stats_json(stats))
    else:
        print(format_stats_text(stats))


def cmd_query(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    blocks: list[tuple[str | None, str]] = []
    context_note = None

    if args.from_note:
        matches = _find_matching_notes(ws, args.from_note)
        if not matches:
            print(f"No notes matching '{args.from_note}'.", file=sys.stderr)
            sys.exit(1)
        context_note = matches[0]
        extracted = extract_ledger_blocks_with_titles(context_note.content)
        if not extracted:
            print(f"No ```ledger blocks found in '{context_note.title}'.", file=sys.stderr)
            sys.exit(1)
        blocks = [(b.title, b.query) for b in extracted]
    elif args.query:
        blocks = [(None, args.query)]
    else:
        blocks = [(None, "TABLE title, kind, status, word_count, mtime FROM * SORT mtime DESC")]

    for idx, (label, q) in enumerate(blocks):
        try:
            res = run_ledger_query(ws, q, context_note=context_note)
        except LedgerSyntaxError as exc:
            print(f"Query error: {exc}", file=sys.stderr)
            sys.exit(1)
        if idx > 0 and not args.as_json:
            print()
        if args.as_json:
            print(format_result_json(res))
        else:
            if label and len(blocks) > 1:
                print(f"── {sanitize_terminal_text(label)} ──")
            print(format_result_text(res))
