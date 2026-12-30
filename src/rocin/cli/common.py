"""Shared workspace resolution, editor invocation, matching, and formatting helpers for Scribe CLI."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from rocin.core import (
    Workspace,
    detect_cwd_project,
    get_workspace,
    is_icloud_evicted,
    is_rocin_project_dir,
    list_projects,
    materialize_icloud_file,
)
from rocin.core.io_utils import format_bytes as _format_bytes
from rocin.core.io_utils import short_home_path as _friendly_dir_label


def get_editor_cmd() -> list[str]:
    for env_var in ("VISUAL", "EDITOR"):
        raw = os.environ.get(env_var, "").strip()
        if not raw:
            continue
        try:
            parts = shlex.split(raw)
        except ValueError as exc:
            print(f"Warning: ignoring invalid {env_var} value ({exc}).", file=sys.stderr)
            continue
        if parts and shutil.which(parts[0]):
            return parts
        if parts:
            print(
                f"Warning: {env_var} command '{parts[0]}' not found in PATH; falling back.",
                file=sys.stderr,
            )
    for candidate in ("vim", "nvim", "micro", "nano"):
        if shutil.which(candidate):
            return [candidate]
    raise RuntimeError(
        "No supported editor found. Set $VISUAL or $EDITOR, or install vim, nvim, micro, or nano."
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


def _find_matching_notes(ws: Workspace, query: str, *, notes: list | None = None) -> list:
    all_notes = (
        notes
        if notes is not None
        else sorted(ws.iter_notes(), key=lambda n: n.mtime, reverse=True)
    )
    q = query.strip().lower()
    if not q:
        return all_notes
    normalized_tag = q if q.startswith(":") else f":{q}"
    return [
        n
        for n in all_notes
        if q in n.title.lower()
        or q in n.path.name.lower()
        or normalized_tag in [t.lower() for t in n.tags]
    ]
