"""Scribe CLI: fast terminal capture, query, template, snapshot, and compile tool for Rocin."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from rocin import __version__
from rocin.core import (
    BUILTIN_DIRS,
    DEMO_PROJECT_NAME,
    STORAGE_MODES,
    Binder,
    LedgerSyntaxError,
    Workspace,
    compile_manuscript,
    create_demo_project,
    create_project,
    create_schema_file,
    create_snapshot,
    default_custom_template,
    describe_storage_root,
    detect_cwd_project,
    discover_schemas,
    ensure_rocin_gitignore,
    exists_or_evicted,
    extract_ledger_blocks_with_titles,
    format_result_json,
    format_result_text,
    get_root_dir,
    get_workspace,
    init_external_project,
    is_icloud_evicted,
    is_rocin_project_dir,
    link_external_project,
    list_linked_projects,
    list_projects,
    list_snapshots,
    load_config,
    load_local_settings,
    looks_like_path,
    materialize_icloud_file,
    matches_where,
    normalize_template_name,
    run_ledger_query,
    sanitize_tag,
    save_config,
    set_storage_root,
    unlink_external_project,
    validate_template_name,
    validate_workspace_schemas,
)
from rocin.core.frontmatter import parse_where_clauses, sanitize_terminal_text
from rocin.core.workspace import ensure_no_symlink_components


def _collect_long_flags(parser: argparse.ArgumentParser) -> set[str]:
    """Recursively derive all --long flags directly from the argparse definition."""
    flags: set[str] = set()
    for action in parser._actions:
        for opt in action.option_strings:
            if opt.startswith("--"):
                flags.add(opt[2:])
        if isinstance(action, argparse._SubParsersAction):
            for subparser in action.choices.values():
                flags.update(_collect_long_flags(subparser))
    return flags


def get_editor_cmd() -> list[str]:
    raw = os.environ.get("EDITOR", "").strip()
    if raw:
        try:
            parts = shlex.split(raw)
        except ValueError as exc:
            print(f"Warning: ignoring invalid EDITOR value ({exc}).", file=sys.stderr)
            parts = []
        if parts and shutil.which(parts[0]):
            return parts
    for candidate in ("vim", "nvim", "micro", "nano"):
        if shutil.which(candidate):
            return [candidate]
    raise RuntimeError(
        "No supported editor found. Set $EDITOR or install vim, nvim, micro, or nano."
    )


def open_in_editor(ws: Workspace, filepath: Path, *, allow_global_templates: bool = False) -> None:
    resolved = ws.ensure_inside_workspace(filepath, allow_global_templates=allow_global_templates)
    if is_icloud_evicted(resolved) and not materialize_icloud_file(resolved):
        print(
            f"Error: '{resolved.name}' is offloaded in iCloud and could not be downloaded right now.",
            file=sys.stderr,
        )
        sys.exit(1)
    try:
        cmd = get_editor_cmd() + [str(resolved)]
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    subprocess.run(cmd, shell=False, check=False)


def _resolve_external_dir(raw_dir: str, *, readonly: bool = False) -> Workspace:
    candidate = Path(raw_dir).expanduser()
    if candidate.is_symlink():
        print(f"Refusing to open symlinked directory: {candidate}", file=sys.stderr)
        sys.exit(1)
    if not candidate.exists() or not candidate.is_dir():
        print(
            f"Directory not found: {candidate}. Initialize it with 'scribe init {raw_dir}'.",
            file=sys.stderr,
        )
        sys.exit(1)
    resolved = candidate.resolve()
    if not is_rocin_project_dir(resolved):
        print(
            f"'{resolved}' is not initialized as a Rocin project yet. "
            f"Run 'scribe init {raw_dir}' first.",
            file=sys.stderr,
        )
        sys.exit(1)
    ws = Workspace(base_dir=resolved)
    if not readonly:
        ws.init()
    return ws


def _resolve_workspace(args: argparse.Namespace, *, readonly: bool = False) -> Workspace:
    dir_arg = getattr(args, "dir", None)
    if dir_arg:
        return _resolve_external_dir(dir_arg, readonly=readonly)

    project = getattr(args, "project", None)
    if project:
        try:
            ws = get_workspace(project=project)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
        if ws.is_project and not ws.base_dir.exists():
            available = ", ".join(list_projects()) or "(none)"
            print(
                f"Unknown project '{project}'. Available projects: {available}. "
                f"Create it with 'scribe projects new {project}'.",
                file=sys.stderr,
            )
            sys.exit(1)
        if not readonly:
            ws.init()
        return ws

    cwd_project = detect_cwd_project()
    if cwd_project is not None:
        ws = Workspace(base_dir=cwd_project)
        if not readonly:
            ws.init()
        return ws

    ws = get_workspace(project=None)
    if not readonly:
        ws.init()
    return ws


def _parse_set_pairs(raw_pairs: list[str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in raw_pairs or []:
        if "=" not in item:
            print(f"Invalid --set value '{item}'. Expected key=value.", file=sys.stderr)
            sys.exit(1)
        key, val = item.split("=", 1)
        key = key.strip()
        if not key:
            print(f"Invalid --set value '{item}'. Key cannot be empty.", file=sys.stderr)
            sys.exit(1)
        result[key] = val.strip()
    return result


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


def _find_matching_notes(ws: Workspace, query: str) -> list:
    notes = sorted(ws.iter_notes(), key=lambda n: n.mtime, reverse=True)
    q = query.strip().lower()
    if not q:
        return notes
    normalized_tag = q if q.startswith(":") else f":{q}"
    return [
        n
        for n in notes
        if q in n.title.lower()
        or q in n.path.name.lower()
        or normalized_tag in [t.lower() for t in n.tags]
    ]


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

    matches = _find_matching_notes(ws, q)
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


def _friendly_dir_label(path: Path) -> str:
    text = str(path)
    home = str(Path.home())
    if text.startswith(home):
        return "~" + text[len(home) :]
    return text


def cmd_init(args: argparse.Namespace) -> None:
    target = Path(args.path or ".").expanduser()
    try:
        ws, added_ignores = init_external_project(
            target,
            add_gitignore=bool(args.gitignore or args.ignore_snapshots),
            include_snapshots_in_gitignore=bool(args.ignore_snapshots),
        )
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    cfg = load_config()
    cfg["active_project"] = None
    cfg["active_external_dir"] = str(ws.base_dir)
    save_config(cfg)
    print(f"Initialized Rocin project '{ws.name}' at {ws.base_dir}")
    if added_ignores:
        print(f"Updated .gitignore with: {', '.join(added_ignores)}")
    elif ws.is_git_repo and not args.gitignore and not args.ignore_snapshots:
        print(
            "Git repository detected. Run 'scribe init --gitignore' inside this folder "
            "to ignore exports/ and .trash/."
        )


def cmd_projects_list(args: argparse.Namespace) -> None:
    projects = list_projects()
    linked = list_linked_projects()
    cfg = load_config()
    active_proj = cfg.get("active_project")
    active_ext = cfg.get("active_external_dir")
    active_ext_resolved = (
        str(Path(str(active_ext)).expanduser().resolve())
        if isinstance(active_ext, str) and active_ext.strip()
        else None
    )
    print(f"Storage: {describe_storage_root()}")
    if not projects and not linked:
        print("No projects yet. Create one with: scribe projects new <name>  (or: scribe init <path>)")
        return
    for name in projects:
        marker = " *" if (name == active_proj and not active_ext_resolved) else ""
        print(f"{name}{marker}")
    for ext_path in linked:
        git_tag = " · git" if (ext_path / ".git").exists() else ""
        marker = " *" if str(ext_path) == active_ext_resolved else ""
        print(f"{ext_path.name}  [{_friendly_dir_label(ext_path)}{git_tag}]{marker}")


def cmd_projects_new(args: argparse.Namespace) -> None:
    try:
        ws = create_project(args.name)
    except (ValueError, FileExistsError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    cfg = load_config()
    cfg["active_project"] = ws.project
    cfg["active_external_dir"] = None
    save_config(cfg)
    print(f"Created project '{ws.project}' at {ws.base_dir}")


def cmd_projects_use(args: argparse.Namespace) -> None:
    raw = args.name.strip()
    cfg = load_config()
    if looks_like_path(raw):
        ws = _resolve_external_dir(raw)
        link_external_project(ws.base_dir)
        cfg = load_config()
        cfg["active_project"] = None
        cfg["active_external_dir"] = str(ws.base_dir)
        save_config(cfg)
        print(f"Active project set to external folder '{ws.base_dir}'.")
        return
    name = raw.lower()
    if name in {"global", "default", "none"}:
        cfg["active_project"] = None
        cfg["active_external_dir"] = None
        save_config(cfg)
        print("Active project cleared (using global workspace).")
        return
    if name not in list_projects():
        available = ", ".join(list_projects()) or "(none)"
        print(f"Unknown project '{name}'. Available: {available}.", file=sys.stderr)
        sys.exit(1)
    cfg["active_project"] = name
    cfg["active_external_dir"] = None
    save_config(cfg)
    print(f"Active project set to '{name}'.")


def cmd_projects_link(args: argparse.Namespace) -> None:
    try:
        resolved = link_external_project(args.path)
    except (ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    if not is_rocin_project_dir(resolved):
        print(
            f"Linked folder {resolved} (not initialized yet — run 'scribe init {args.path}' to add binder.yaml)."
        )
    else:
        print(f"Linked project '{resolved.name}' at {resolved}")


def cmd_projects_unlink(args: argparse.Namespace) -> None:
    if unlink_external_project(args.path):
        print(f"Unlinked '{args.path}' from Rocin project list (files on disk untouched).")
    else:
        print(f"No linked project matching '{args.path}'.", file=sys.stderr)
        sys.exit(1)


def cmd_projects_storage(args: argparse.Namespace) -> None:
    if not args.mode:
        settings = load_local_settings()
        print(f"Storage root: {get_root_dir()}  ({describe_storage_root()})")
        print(f"Configured mode: {settings.get('storage_mode', 'auto')}")
        if os.environ.get("ROCIN_DIR") or os.environ.get("SCRIBE_DIR"):
            print("Note: ROCIN_DIR/SCRIBE_DIR environment variable is currently overriding the default root.")
        return
    try:
        new_root = set_storage_root(args.mode, custom_path=args.custom_path)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    print(f"Default storage mode set to '{args.mode}' -> {new_root}")


def cmd_projects_demo(args: argparse.Namespace) -> None:
    try:
        ws, created = create_demo_project(name=args.name, overwrite=args.reset)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    cfg = load_config()
    cfg["active_project"] = ws.project
    cfg["active_external_dir"] = None
    save_config(cfg)
    if created:
        print(f"Created Don Quixote demo project '{ws.project}' at {ws.base_dir}")
    else:
        print(
            f"Demo project '{ws.project}' already exists at {ws.base_dir} "
            "(active project set; pass --reset to restore defaults)."
        )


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


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f}KB"
    return f"{num_bytes / (1024 * 1024):.1f}MB"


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


def normalize_argv(argv: list[str], known_long_flags: set[str] | None = None) -> list[str]:
    flags = known_long_flags if known_long_flags is not None else _collect_long_flags(build_parser())
    normalized = []
    for arg in argv:
        if arg.startswith("—"):
            flag_name = arg[1:].split("=", 1)[0]
            if flag_name in flags:
                normalized.append("--" + arg[1:])
                continue
        normalized.append(arg)
    return normalized


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scribe",
        description="Lightweight iCloud Markdown CLI tool for Rocin.",
    )
    parser.add_argument("--version", action="version", version=f"scribe (Rocin {__version__})")
    parser.add_argument("-p", "--project", help="Target a specific managed Rocin project (use -C for folder paths)")
    parser.add_argument("-C", "--dir", metavar="PATH", help="Run against a standalone project folder or Git repo")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize any directory or Git repo as a Rocin project")
    p_init.add_argument("path", nargs="?", default=".", help="Directory path to initialize (default: current folder)")
    p_init.add_argument(
        "--gitignore",
        action="store_true",
        help="Add exports/ and .trash/ to .gitignore inside a Git repository",
    )
    p_init.add_argument(
        "--ignore-snapshots",
        action="store_true",
        help="Also add .snapshots/ to .gitignore (implies --gitignore)",
    )
    p_init.set_defaults(func=cmd_init)

    p_new = sub.add_parser("new", help="Create a new note from any template")
    p_new.add_argument("title", help="Title or character name")
    p_new.add_argument("-t", "--template", help="Template name (see 'scribe templates')")
    p_new.add_argument("tags", nargs="*", help="Optional tags like :scene :draft")
    p_new.add_argument(
        "--set",
        dest="set_fields",
        action="append",
        metavar="KEY=VAL",
        help="Set custom YAML frontmatter key/value (repeatable)",
    )
    p_new.add_argument("--no-edit", action="store_true", help="Create file without opening editor")
    p_new.set_defaults(func=cmd_new)

    p_open = sub.add_parser("open", help="Open an existing note by title, filename, or tag")
    p_open.add_argument("query", nargs="?", help="Title fragment, filename, or :tag")
    p_open.add_argument("--last", action="store_true", help="Open most recently modified matching note")
    p_open.set_defaults(func=cmd_open)

    p_quick = sub.add_parser("quick", help="Append a quick timestamped note to scratchpad.md")
    p_quick.add_argument("note", help="Quick note text")
    p_quick.add_argument("tags", nargs="*", help="Optional tags like :idea")
    p_quick.set_defaults(func=cmd_quick)

    p_list = sub.add_parser("list", help="List notes, optionally filtered by tag, kind, or YAML fields")
    p_list.add_argument("tag", nargs="?", help="Optional tag filter, e.g. :character")
    p_list.add_argument("-k", "--kind", help="Filter by template/kind name (e.g. entry, location)")
    p_list.add_argument(
        "--where",
        action="append",
        metavar="KEY=VAL",
        help="Filter by custom YAML frontmatter field (repeatable)",
    )
    p_list.set_defaults(func=cmd_list)

    p_find = sub.add_parser("find", help="Search notes by keyword, tag, or YAML fields")
    p_find.add_argument("query", help="Search term")
    p_find.add_argument(
        "--where",
        action="append",
        metavar="KEY=VAL",
        help="Filter by custom YAML frontmatter field (repeatable)",
    )
    p_find.set_defaults(func=cmd_find)

    p_tpl = sub.add_parser("templates", help="List, create, or edit note templates")
    p_tpl.set_defaults(func=cmd_templates_list)
    tpl_sub = p_tpl.add_subparsers(dest="templates_command")

    p_tpl_list = tpl_sub.add_parser("list", help="List available templates")
    p_tpl_list.set_defaults(func=cmd_templates_list)

    p_tpl_new = tpl_sub.add_parser("new", help="Create a new custom template")
    p_tpl_new.add_argument("name", help="Template name (e.g. location, scene)")
    p_tpl_new.add_argument("--no-edit", action="store_true", help="Create template without opening editor")
    p_tpl_new.set_defaults(func=cmd_templates_new)

    p_tpl_edit = tpl_sub.add_parser("edit", help="Edit an existing template")
    p_tpl_edit.add_argument("name", help="Template name to edit")
    p_tpl_edit.set_defaults(func=cmd_templates_edit)

    p_proj = sub.add_parser("projects", help="Manage Rocin writing projects")
    p_proj.set_defaults(func=cmd_projects_list)
    proj_sub = p_proj.add_subparsers(dest="projects_command")

    p_proj_list = proj_sub.add_parser("list", help="List Rocin projects")
    p_proj_list.set_defaults(func=cmd_projects_list)

    p_proj_new = proj_sub.add_parser("new", help="Create a new Rocin project")
    p_proj_new.add_argument("name", help="Project name (e.g. winter-crown)")
    p_proj_new.set_defaults(func=cmd_projects_new)

    p_proj_use = proj_sub.add_parser("use", help="Set the active Rocin project (name or folder path)")
    p_proj_use.add_argument("name", help="Project name, folder path, or 'global'")
    p_proj_use.set_defaults(func=cmd_projects_use)

    p_proj_link = proj_sub.add_parser("link", help="Bookmark an external folder or Git repo in Ctrl-K P")
    p_proj_link.add_argument("path", help="Directory path to bookmark")
    p_proj_link.set_defaults(func=cmd_projects_link)

    p_proj_unlink = proj_sub.add_parser("unlink", help="Remove an external folder bookmark (keeps files on disk)")
    p_proj_unlink.add_argument("path", help="Directory path to unlink")
    p_proj_unlink.set_defaults(func=cmd_projects_unlink)

    p_proj_storage = proj_sub.add_parser(
        "storage",
        help="View or switch default storage location (auto, icloud, local, custom)",
    )
    p_proj_storage.add_argument(
        "mode",
        nargs="?",
        choices=list(STORAGE_MODES),
        help="Storage mode: auto, icloud, local (~/Rocin), or custom",
    )
    p_proj_storage.add_argument("custom_path", nargs="?", help="Directory path when mode is 'custom'")
    p_proj_storage.set_defaults(func=cmd_projects_storage)

    p_proj_demo = proj_sub.add_parser(
        "demo",
        help="Create the built-in Don Quixote ('la-mancha') demo project",
    )
    p_proj_demo.add_argument(
        "--name",
        default=DEMO_PROJECT_NAME,
        help=f"Project name (default: {DEMO_PROJECT_NAME})",
    )
    p_proj_demo.add_argument(
        "--reset",
        action="store_true",
        help="Reset an existing demo project back to defaults",
    )
    p_proj_demo.set_defaults(func=cmd_projects_demo)

    p_snap = sub.add_parser("snapshot", help="Take a plain-file snapshot of a note")
    p_snap.add_argument("query", help="Title fragment or filename")
    p_snap.add_argument("-l", "--label", help="Optional snapshot label")
    p_snap.set_defaults(func=cmd_snapshot)

    p_snaps = sub.add_parser("snapshots", help="List snapshots for a note")
    p_snaps.add_argument("query", help="Title fragment or filename")
    p_snaps.set_defaults(func=cmd_snapshots)

    p_comp = sub.add_parser("compile", help="Compile Draft binder into a manuscript")
    p_comp.add_argument(
        "-f",
        "--format",
        default="markdown",
        choices=["markdown", "md", "html", "pdf", "docx", "epub"],
        help="Output format (default: markdown)",
    )
    p_comp.add_argument("-o", "--output", help="Output file path")
    p_comp.add_argument("--title", help="Override manuscript title")
    p_comp.add_argument("--author", help="Author name")
    p_comp.set_defaults(func=cmd_compile)

    p_query = sub.add_parser("query", help="Run a Ledger TABLE/LIST query across notes")
    p_query.add_argument("query", nargs="?", help='Ledger query, e.g. \'TABLE title, pov, status FROM draft\'')
    p_query.add_argument(
        "--from-note",
        help="Execute ```ledger blocks embedded in the matching note",
    )
    p_query.add_argument("--json", dest="as_json", action="store_true", help="Output JSON")
    p_query.set_defaults(func=cmd_query)

    p_sch = sub.add_parser("schemas", help="List, create, edit, or validate YAML UI schemas")
    p_sch.set_defaults(func=cmd_schemas_list)
    sch_sub = p_sch.add_subparsers(dest="schemas_command")

    p_sch_list = sch_sub.add_parser("list", help="List available YAML UI schemas")
    p_sch_list.set_defaults(func=cmd_schemas_list)

    p_sch_new = sch_sub.add_parser("new", help="Create a custom YAML UI schema file")
    p_sch_new.add_argument("name", help="Template/kind name (e.g. scene, location)")
    p_sch_new.add_argument("--no-edit", action="store_true", help="Create schema without opening editor")
    p_sch_new.set_defaults(func=cmd_schemas_new)

    p_sch_edit = sch_sub.add_parser("edit", help="Edit a YAML UI schema (materializing built-in if needed)")
    p_sch_edit.add_argument("name", help="Schema kind name")
    p_sch_edit.set_defaults(func=cmd_schemas_edit)

    p_sch_val = sch_sub.add_parser("validate", help="Validate notes against their YAML schemas")
    p_sch_val.add_argument("kind", nargs="?", help="Optional kind filter (e.g. scene, character)")
    p_sch_val.set_defaults(func=cmd_schemas_validate)

    p_trash = sub.add_parser("trash", help="List, restore, or empty archived notes in .trash/")
    p_trash.set_defaults(func=cmd_trash_list)
    trash_sub = p_trash.add_subparsers(dest="trash_command")

    p_trash_list = trash_sub.add_parser("list", help="List archived notes in .trash/")
    p_trash_list.set_defaults(func=cmd_trash_list)

    p_trash_restore = trash_sub.add_parser("restore", help="Restore an archived note from .trash/")
    p_trash_restore.add_argument("query", help="Title fragment or trashed filename")
    p_trash_restore.set_defaults(func=cmd_trash_restore)

    p_trash_empty = trash_sub.add_parser("empty", help="Permanently empty archived notes in .trash/")
    p_trash_empty.add_argument(
        "--older-than",
        type=int,
        default=None,
        metavar="DAYS",
        help="Only delete trashed notes older than DAYS days",
    )
    p_trash_empty.set_defaults(func=cmd_trash_empty)

    return parser


def _reorder_new_subcommand_args(argv: list[str]) -> list[str]:
    """Allow intermixed flags and positional tags in 'scribe new' on Python 3.11."""
    idx = 0
    while idx < len(argv):
        tok = argv[idx]
        if tok in ("-p", "--project", "-C", "--dir"):
            idx += 2
            continue
        if (
            tok.startswith("--project=")
            or tok.startswith("--dir=")
            or (tok.startswith("-C") and len(tok) > 2)
            or tok in ("-h", "--help", "--version")
        ):
            idx += 1
            continue
        break
    if idx >= len(argv) or argv[idx] != "new":
        return argv

    prefix = argv[: idx + 1]
    rest = argv[idx + 1 :]
    opts: list[str] = []
    pos: list[str] = []
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok == "--":
            pos.extend(rest[i:])
            break
        if tok in ("-t", "--template", "--set"):
            opts.append(tok)
            if i + 1 < len(rest):
                opts.append(rest[i + 1])
                i += 2
            else:
                i += 1
            continue
        if (
            tok.startswith("--template=")
            or tok.startswith("--set=")
            or (tok.startswith("-t") and len(tok) > 2)
            or tok in ("--no-edit", "-h", "--help")
        ):
            opts.append(tok)
            i += 1
            continue
        pos.append(tok)
        i += 1
    return prefix + opts + pos


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    raw_argv = sys.argv[1:] if argv is None else argv
    normalized = normalize_argv(raw_argv, _collect_long_flags(parser))
    args = parser.parse_args(_reorder_new_subcommand_args(normalized))
    args.func(args)


if __name__ == "__main__":
    main()
