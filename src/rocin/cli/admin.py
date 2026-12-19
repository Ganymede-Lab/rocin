"""Scribe CLI templates, YAML schemas, and recoverable trash management commands."""

from __future__ import annotations

import argparse
import sys

from rocin.cli.common import _format_bytes, _resolve_workspace, open_in_editor
from rocin.core import (
    BUILTIN_DIRS,
    Binder,
    create_schema_file,
    default_custom_template,
    discover_schemas,
    exists_or_evicted,
    normalize_template_name,
    validate_template_name,
    validate_workspace_schemas,
)
from rocin.core.frontmatter import sanitize_terminal_text
from rocin.core.workspace import ensure_no_symlink_components


def cmd_templates_list(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    templates = ws.discover_templates()
    if not templates:
        print("No templates found.")
        return
    name_width = max(len(name) for name in templates)
    for name, path in templates.items():
        folder = f"{ws.get_kind_dir(name).name}/"
        if ws.is_project and path.parent.resolve() == ws.templates_dir.resolve():
            origin = "project"
        elif name in BUILTIN_DIRS or name == "scene":
            origin = "built-in"
        else:
            origin = "custom"
        print(f"{name:{name_width}}  -> {folder:14} ({origin}, {path.name})")


def cmd_templates_new(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    name, error = validate_template_name(args.name)
    if error or name is None:
        print(error, file=sys.stderr)
        sys.exit(1)

    target_dir = ws.templates_dir if ws.is_project else ws.global_templates_dir
    target_root = ws.base_dir if ws.is_project else ws.root_dir
    try:
        ensure_no_symlink_components(target_dir, target_root, allow_root=True)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    target_dir.mkdir(parents=True, exist_ok=True)
    tpl_path = target_dir / f"{name}.md"
    if exists_or_evicted(tpl_path):
        print(
            f"Template '{name}' already exists ({tpl_path}). "
            f"Use 'scribe templates edit {name}' to edit it.",
            file=sys.stderr,
        )
        sys.exit(1)

    with tpl_path.open("x", encoding="utf-8") as handle:
        handle.write(default_custom_template(name))

    print(f"Created template {tpl_path}")
    if not args.no_edit:
        open_in_editor(ws, tpl_path, allow_global_templates=True)


def cmd_templates_edit(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    templates = ws.discover_templates()
    name = normalize_template_name(args.name)
    if name not in templates:
        available = ", ".join(sorted(templates)) or "(none)"
        print(f"Unknown template '{args.name}'. Available templates: {available}.", file=sys.stderr)
        sys.exit(1)
    open_in_editor(ws, templates[name], allow_global_templates=True)


def cmd_schemas_list(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    schemas = discover_schemas(ws)
    if not schemas:
        print("No schemas found.")
        return
    width = max(len(k) for k in schemas)
    for kind, schema in sorted(schemas.items()):
        widgets = ", ".join(f"{f.name}:{f.widget}" for f in schema.fields) or "(none)"
        print(f"{sanitize_terminal_text(kind):{width}}  [{schema.origin:8}]  {sanitize_terminal_text(widgets)}")


def cmd_schemas_new(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    try:
        path = create_schema_file(ws, args.name, overwrite=False)
    except (ValueError, FileExistsError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    print(f"Created schema {path}")
    if not args.no_edit:
        open_in_editor(ws, path, allow_global_templates=True)


def cmd_schemas_edit(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    kind = normalize_template_name(args.name)
    schemas = discover_schemas(ws)
    if kind in schemas and schemas[kind].path is not None:
        open_in_editor(ws, schemas[kind].path, allow_global_templates=True)
        return
    try:
        path = create_schema_file(ws, kind, overwrite=False)
    except (ValueError, FileExistsError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    print(f"Materialized schema to {path}")
    open_in_editor(ws, path, allow_global_templates=True)


def cmd_schemas_validate(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    issues = validate_workspace_schemas(ws, kind_filter=args.kind)
    if not issues:
        print("All notes match their YAML schemas.")
        return
    for issue in issues:
        print(
            f"[INVALID] {sanitize_terminal_text(issue.note_title)} "
            f"({sanitize_terminal_text(issue.note_path.name)}) · "
            f"{sanitize_terminal_text(issue.field)}: {sanitize_terminal_text(issue.message)}"
        )
    sys.exit(1)


def cmd_trash_list(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args, readonly=True)
    items = ws.list_trash()
    if not items:
        print("Trash is empty.")
        return
    total_bytes = sum(i.size_bytes for i in items)
    for item in items:
        stamp = sanitize_terminal_text(item.trashed_at[:16].replace("T", " "))
        print(
            f"{stamp}  [{sanitize_terminal_text(item.kind):9}]  "
            f"{sanitize_terminal_text(item.title)}  "
            f"({_format_bytes(item.size_bytes)})  <- "
            f"{sanitize_terminal_text(item.original_rel_path)}  "
            f"[{sanitize_terminal_text(item.trashed_name)}]"
        )
    print(f"\n{len(items)} archived note(s), {_format_bytes(total_bytes)} total.")


def cmd_trash_restore(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    items = ws.list_trash()
    needle = args.query.strip().lower()
    matches = [
        item
        for item in items
        if needle in item.trashed_name.lower()
        or needle in item.title.lower()
        or needle in item.original_rel_path.lower()
    ]
    if not matches:
        print(f"No trashed note matching '{args.query}'.", file=sys.stderr)
        sys.exit(1)
    target = matches[0]
    binder = Binder(ws) if ws.is_project else None
    try:
        restored = ws.restore_trashed_note(target.trashed_name, binder=binder)
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"Restore failed: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"Restored '{target.title}' to {restored.relative_to(ws.base_dir)}")


def cmd_trash_empty(args: argparse.Namespace) -> None:
    ws = _resolve_workspace(args)
    older_than = args.older_than
    if older_than is not None and older_than < 0:
        print("--older-than must be a non-negative integer.", file=sys.stderr)
        sys.exit(1)
    removed, freed = ws.empty_trash(older_than_days=older_than)
    if removed == 0:
        if older_than is not None:
            print(f"No trashed notes older than {older_than} day(s).")
        else:
            print("Trash is already empty.")
        return
    print(f"Permanently deleted {removed} trashed note(s) ({_format_bytes(freed)} freed).")
