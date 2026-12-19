"""Scribe CLI project, external folder/Git repo, storage root, and demo commands."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from rocin.cli.common import _friendly_dir_label
from rocin.core import (
    DEMO_PROJECT_NAME,
    create_demo_project,
    create_project,
    describe_storage_root,
    get_root_dir,
    init_external_project,
    is_rocin_project_dir,
    link_external_project,
    list_linked_projects,
    list_projects,
    load_config,
    load_local_settings,
    looks_like_path,
    save_config,
    set_storage_root,
    unlink_external_project,
)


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
