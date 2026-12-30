"""Scribe CLI note creation, opening, quick-capture, listing, and search commands."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from rocin.cli.common import (
    _find_matching_notes,
    _parse_set_pairs,
    _resolve_workspace,
    open_in_editor,
)
from rocin.core import matches_where, normalize_template_name, sanitize_tag
from rocin.core.frontmatter import parse_where_clauses, sanitize_terminal_text


def cmd_new(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    extra_meta = _parse_set_pairs(args.set_fields)
    try:
        note = ws.create_note(
            title=args.title,
            template=args.template,
            tags=args.tags,
            extra_meta=extra_meta or None,
            extra_vars=extra_meta or None,
        )
    except (ValueError, KeyError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    print(f"Created {note.path}")
    if not args.no_edit:
        open_in_editor(ws, note.path)


def cmd_open(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    notes = sorted(ws.iter_notes(), key=lambda n: n.mtime, reverse=True)
    if not notes:
        print("No notes found yet.")
        return

    q = (args.query or "").strip().lower()
    if not q:
        open_in_editor(ws, notes[0].path)
        return

    matches = _find_matching_notes(ws, q, notes=notes)
    if not matches:
        print(f"No notes matching '{args.query}'.")
        return

    if len(matches) == 1 or args.last:
        open_in_editor(ws, matches[0].path)
        return

    kind_width = max(9, max(len(n.kind) for n in matches))
    print(f"Multiple matches for '{args.query}':")
    for idx, n in enumerate(matches, start=1):
        tags_str = sanitize_terminal_text(" ".join(n.tags))
        clean_title = sanitize_terminal_text(n.title)
        clean_kind = sanitize_terminal_text(n.kind)
        clean_name = sanitize_terminal_text(n.path.name)
        print(f"  {idx}) [{clean_kind:{kind_width}}] {clean_title}  {tags_str}  ({clean_name})")

    try:
        choice = input("Open number (or Enter to cancel): ").strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return

    if not choice:
        return
    if not choice.isdigit():
        print(f"Invalid selection: '{choice}'.")
        return
    pick = int(choice)
    if 1 <= pick <= len(matches):
        open_in_editor(ws, matches[pick - 1].path)
    else:
        print(f"Selection out of range (1-{len(matches)}).")


def cmd_quick(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    try:
        target = ws.append_quick(args.note, args.tags)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    print(f"Logged to {target.name}")


def cmd_list(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    tag_filter = sanitize_tag(args.tag) if args.tag else None
    if args.tag and not tag_filter:
        print(f"Invalid tag filter '{args.tag}'.")
        return

    where_filters: list[tuple[str, str]] = []
    if args.where:
        try:
            where_filters = parse_where_clauses(args.where)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)

    notes = ws.iter_notes()
    if tag_filter:
        target = tag_filter.lower()
        notes = [n for n in notes if any(t.lower() == target for t in n.tags)]
    if args.kind:
        kind_filter = normalize_template_name(args.kind)
        notes = [n for n in notes if n.kind.lower() == kind_filter]
    if where_filters:
        notes = [n for n in notes if matches_where(n.meta, where_filters)]

    notes.sort(key=lambda n: n.mtime, reverse=True)
    if not notes:
        print("No matching notes found.")
        return

    kind_width = max(9, max(len(n.kind) for n in notes))
    for n in notes:
        dt = datetime.fromtimestamp(n.mtime).strftime("%Y-%m-%d %H:%M")
        tags_str = sanitize_terminal_text(" ".join(n.tags))
        cloud_tag = " [iCloud]" if n.evicted else ""
        clean_kind = sanitize_terminal_text(n.kind)
        clean_title = sanitize_terminal_text(n.title)
        clean_name = sanitize_terminal_text(n.path.name)
        print(f"[{clean_kind:{kind_width}}] {dt}  {clean_title}{cloud_tag}  {tags_str}  ({clean_name})")


def cmd_find(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    where_filters: list[tuple[str, str]] = []
    if args.where:
        try:
            where_filters = parse_where_clauses(args.where)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)

    query = args.query.lower()
    matches = []
    for n in ws.iter_notes():
        if where_filters and not matches_where(n.meta, where_filters):
            continue
        if query in n.content.lower() or query in n.title.lower():
            matches.append(n)
    matches.sort(key=lambda n: n.mtime, reverse=True)
    if not matches:
        print(f"No matches for '{args.query}'.")
        return

    kind_width = max(9, max(len(n.kind) for n in matches))
    for n in matches:
        tags_str = sanitize_terminal_text(" ".join(n.tags))
        clean_kind = sanitize_terminal_text(n.kind)
        clean_title = sanitize_terminal_text(n.title)
        clean_name = sanitize_terminal_text(n.path.name)
        print(f"[{clean_kind:{kind_width}}] {clean_title}  {tags_str}  -> {clean_name}")
