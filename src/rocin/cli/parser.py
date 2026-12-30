"""Scribe CLI argparse definition and Python 3.11+ argument normalization."""

from __future__ import annotations

import argparse

from rocin import __version__
from rocin.cli.admin import (
    cmd_schemas_edit,
    cmd_schemas_list,
    cmd_schemas_new,
    cmd_schemas_validate,
    cmd_templates_edit,
    cmd_templates_list,
    cmd_templates_new,
    cmd_trash_empty,
    cmd_trash_list,
    cmd_trash_restore,
)
from rocin.cli.manuscript import (
    cmd_compile,
    cmd_query,
    cmd_snapshot,
    cmd_snapshots,
    cmd_stats,
)
from rocin.cli.notes import cmd_find, cmd_list, cmd_new, cmd_open, cmd_quick
from rocin.cli.projects import (
    cmd_init,
    cmd_projects_demo,
    cmd_projects_link,
    cmd_projects_list,
    cmd_projects_new,
    cmd_projects_storage,
    cmd_projects_unlink,
    cmd_projects_use,
)
from rocin.core import DEMO_PROJECT_NAME, STORAGE_MODES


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


def normalize_argv(argv: list[str], known_long_flags: set[str] | None = None) -> list[str]:
    flags = known_long_flags if known_long_flags is not None else _collect_long_flags(build_parser())
    normalized: list[str] = []
    after_double_dash = False
    for arg in argv:
        if after_double_dash:
            normalized.append(arg)
            continue
        if arg == "--":
            after_double_dash = True
            normalized.append(arg)
            continue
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

    p_stats = sub.add_parser("stats", help="Show manuscript word counts by chapter, status, and POV")
    p_stats.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    p_stats.set_defaults(func=cmd_stats)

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
    """Allow intermixed flags and positional tags in 'scribe new' on Python 3.11+."""
    idx = 0
    while idx < len(argv):
        tok = argv[idx]
        if tok == "--":
            return argv
        if tok in ("-p", "--project", "-C", "--dir"):
            idx += 2
            continue
        if (
            tok.startswith("--project=")
            or tok.startswith("--dir=")
            or (tok.startswith("-p") and len(tok) > 2)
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
