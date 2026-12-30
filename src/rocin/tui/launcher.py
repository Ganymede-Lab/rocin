"""CLI entry point and terminal IXON flow-control management for Rocin TUI."""

from __future__ import annotations

import argparse
import sys
import termios
from pathlib import Path
from typing import Any

from rocin import __version__
from rocin.core import (
    create_demo_project,
    create_project,
    init_external_project,
    is_rocin_project_dir,
    link_external_project,
    list_projects,
    looks_like_path,
)

def _disable_ixon() -> list[Any] | None:
    """Disable terminal XON/XOFF flow control so Ctrl-Q and Ctrl-S reach Rocin."""
    if not sys.stdin.isatty():
        return None
    try:
        fd = sys.stdin.fileno()
        old_attrs = termios.tcgetattr(fd)
        new_attrs = list(old_attrs)
        new_attrs[0] = new_attrs[0] & ~termios.IXON
        termios.tcsetattr(fd, termios.TCSANOW, new_attrs)
        return old_attrs
    except (OSError, termios.error, ValueError):
        return None


def _restore_termios(old_attrs: list[Any] | None) -> None:
    if old_attrs is None or not sys.stdin.isatty():
        return
    try:
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, old_attrs)
    except (OSError, termios.error, ValueError):
        pass


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="rocin",
        description="Rocin: WordStar-inspired terminal word processor with Scrivener Binder.",
    )
    parser.add_argument("--version", action="version", version=f"rocin {__version__}")
    parser.add_argument(
        "project",
        nargs="?",
        help="Project name, folder/Git repo path (e.g. '.' or '~/repos/my-novel'), or 'global'",
    )
    parser.add_argument(
        "-p",
        "--project",
        dest="project_flag",
        metavar="NAME_OR_PATH",
        help="Project name or folder path to open (same as positional argument)",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--new-project", metavar="NAME", help="Create and open a new managed project")
    mode_group.add_argument(
        "--init",
        action="store_true",
        help="Initialize the target folder (or current directory) as a standalone Rocin project",
    )
    mode_group.add_argument(
        "--demo",
        action="store_true",
        help="Create (if needed) and open the built-in Don Quixote ('la-mancha') demo project",
    )
    parser.add_argument(
        "--gitignore",
        action="store_true",
        help="When used with --init inside a Git repo, add exports/ and .trash/ to .gitignore",
    )
    parser.add_argument(
        "--theme",
        help="Override startup color theme (built-in or custom themes/<name>.yaml)",
    )
    args = parser.parse_args(argv)

    project = args.project_flag or args.project
    base_dir: Path | None = None
    pending_init_dir: Path | None = None

    if args.demo:
        ws, _ = create_demo_project()
        project = ws.project
    elif args.new_project:
        try:
            ws = create_project(args.new_project)
            project = ws.project
        except (ValueError, FileExistsError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
    elif args.init:
        target = Path(project or ".").expanduser()
        try:
            ws, _ = init_external_project(target, add_gitignore=args.gitignore)
            base_dir = ws.base_dir
            project = None
        except (ValueError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
    elif project and looks_like_path(project):
        target = Path(project).expanduser()
        if target.is_symlink():
            print(f"Refusing to open symlinked directory: {target}", file=sys.stderr)
            sys.exit(1)
        if target.exists() and not target.is_dir():
            print(f"Not a directory: {target}", file=sys.stderr)
            sys.exit(1)
        if target.is_dir() and is_rocin_project_dir(target):
            resolved = target.resolve()
            link_external_project(resolved)
            base_dir = resolved
            project = None
        else:
            pending_init_dir = target
            project = None
    elif project and project.strip().lower() not in {"global", "default"}:
        clean = project.strip().lower()
        existing = list_projects()
        if clean not in existing:
            available = ", ".join(existing) or "(none)"
            print(
                f"Unknown project '{project}'. Available projects: {available}. "
                f"Create it with 'rocin --new-project {project}'.",
                file=sys.stderr,
            )
            sys.exit(1)
        project = clean

    from rocin.tui.app import RocinApp

    old_attrs = _disable_ixon()
    try:
        app = RocinApp(
            project=project,
            theme_override=args.theme,
            base_dir=base_dir,
            pending_init_dir=pending_init_dir,
        )
        app.run()
    finally:
        _restore_termios(old_attrs)
