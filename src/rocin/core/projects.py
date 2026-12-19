"""Managed project registry, external Git/folder discovery, linking, and .gitignore helpers."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import TYPE_CHECKING

from rocin.core.io_utils import atomic_write_text
from rocin.core.templates import NAME_RE

if TYPE_CHECKING:
    from rocin.core.workspace import Workspace


MAX_PROJECT_NAME_LEN = 80


def validate_project_name(raw_name: str) -> tuple[str | None, str | None]:
    name = raw_name.strip().lower()
    if len(name) > MAX_PROJECT_NAME_LEN:
        return None, f"Project name is too long (maximum {MAX_PROJECT_NAME_LEN} characters)."
    if not name or not NAME_RE.match(name):
        return None, (
            f"Invalid project name '{raw_name}'. "
            "Use letters, numbers, hyphens, or underscores (starting with a letter or number)."
        )
    if name in {"global", "default"}:
        return None, f"Project name '{name}' is reserved."
    return name, None


def looks_like_path(raw: str) -> bool:
    """Return True if a CLI/UI project argument looks like a filesystem path."""
    text = raw.strip()
    if not text:
        return False
    if text in (".", ".."):
        return True
    if text.startswith(("./", "../", "/", "~")):
        return True
    if "/" in text or "\\" in text:
        return True
    candidate = Path(text).expanduser()
    return candidate.exists() and candidate.is_dir()


def is_rocin_project_dir(directory: Path) -> bool:
    """Return True if directory has already been initialized as a Rocin project."""
    try:
        resolved = directory.expanduser().resolve()
    except OSError:
        return False
    binder = resolved / "binder.yaml"
    return binder.is_file() and not binder.is_symlink()


def detect_cwd_project(cwd: Path | None = None, root_dir: Path | None = None) -> Path | None:
    """Detect an initialized Rocin project (binder.yaml) in cwd or parent directories."""
    from rocin.core.workspace import get_root_dir

    try:
        current = (cwd or Path.cwd()).expanduser().resolve()
    except OSError:
        return None
    home = Path.home().resolve()
    root = (root_dir or get_root_dir()).expanduser().resolve()

    while True:
        if current == home or current == root:
            return None
        try:
            st = current.stat()
        except OSError:
            return None
        if bool(st.st_mode & stat.S_ISVTX) or bool(st.st_mode & stat.S_IWOTH):
            return None
        if hasattr(os, "getuid") and st.st_uid != os.getuid():
            return None
        if is_rocin_project_dir(current):
            return current
        if (current / ".git").exists():
            return None
        parent = current.parent
        if parent == current:
            return None
        current = parent


def ensure_rocin_gitignore(project_dir: Path, include_snapshots: bool = False) -> list[str]:
    """Safely append Rocin local/generated paths to .gitignore without duplicating entries."""
    resolved_dir = project_dir.expanduser().resolve()
    gitignore_path = resolved_dir / ".gitignore"
    if gitignore_path.is_symlink():
        raise ValueError(f"Refusing to modify symlinked .gitignore: {gitignore_path}")

    existing_text = ""
    if gitignore_path.exists():
        existing_text = gitignore_path.read_text(encoding="utf-8", errors="replace")
    existing_lines = {line.strip() for line in existing_text.splitlines()}

    desired = ["exports/", ".trash/"]
    if include_snapshots:
        desired.append(".snapshots/")

    to_add = [entry for entry in desired if entry not in existing_lines and entry.rstrip("/") not in existing_lines]
    if not to_add:
        return []

    block_lines = ["# Rocin generated / local files", *to_add]
    block = "\n".join(block_lines) + "\n"
    if existing_text:
        sep = "\n" if existing_text.endswith("\n") else "\n\n"
        if existing_text.endswith("\n\n"):
            sep = ""
        new_text = existing_text + sep + block
    else:
        new_text = block
    atomic_write_text(gitignore_path, new_text)
    return to_add


def list_projects(root_dir: Path | None = None) -> list[str]:
    from rocin.core.workspace import get_root_dir

    root = (root_dir or get_root_dir()).expanduser()
    projects_dir = root / "projects"
    if not projects_dir.exists():
        return []
    result: list[str] = []
    for entry in sorted(projects_dir.iterdir(), key=lambda p: p.name.lower()):
        if entry.is_symlink() or not entry.is_dir() or entry.name.startswith("."):
            continue
        result.append(entry.name)
    return result


def create_project(name: str, root_dir: Path | None = None) -> Workspace:
    from rocin.core.workspace import Workspace, get_root_dir

    valid_name, err = validate_project_name(name)
    if err or valid_name is None:
        raise ValueError(err or f"Invalid project name '{name}'.")
    root = (root_dir or get_root_dir()).expanduser()
    proj_dir = root / "projects" / valid_name
    if proj_dir.exists():
        raise FileExistsError(f"Project '{valid_name}' already exists at {proj_dir}.")
    ws = Workspace(root_dir=root, project=valid_name)
    ws.init()
    return ws


def list_linked_projects(root_dir: Path | None = None) -> list[Path]:
    """Return existing bookmarked external project directories from config.yaml."""
    from rocin.core.workspace import get_root_dir, load_config

    root = (root_dir or get_root_dir()).expanduser()
    cfg = load_config(root)
    raw_list = cfg.get("linked_projects")
    if not isinstance(raw_list, list):
        return []
    seen: set[Path] = set()
    result: list[Path] = []
    for entry in raw_list:
        if not isinstance(entry, str) or not entry.strip():
            continue
        p = Path(entry).expanduser()
        if p.is_symlink() or not p.is_dir():
            continue
        resolved = p.resolve()
        if resolved not in seen:
            seen.add(resolved)
            result.append(resolved)
    return result


def link_external_project(directory: Path | str, root_dir: Path | None = None) -> Path:
    """Bookmark an external project directory in config.yaml so it appears in Ctrl-K P."""
    from rocin.core.workspace import get_root_dir, load_config, save_config

    root = (root_dir or get_root_dir()).expanduser()
    raw = Path(directory).expanduser()
    if raw.is_symlink():
        raise ValueError(f"Refusing to link symlinked directory: {raw}")
    resolved = raw.resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {resolved}")
    cfg = load_config(root)
    existing = list(cfg.get("linked_projects") or [])
    str_path = str(resolved)
    cleaned: list[str] = []
    for item in existing:
        if isinstance(item, str) and item.strip() and item not in cleaned:
            cleaned.append(item)
    if str_path not in cleaned:
        cleaned.append(str_path)
    cfg["linked_projects"] = cleaned
    save_config(cfg, root_dir=root)
    return resolved


def unlink_external_project(directory: Path | str, root_dir: Path | None = None) -> bool:
    """Remove an external directory bookmark from config.yaml without deleting any user files."""
    from rocin.core.workspace import get_root_dir, load_config, save_config

    root = (root_dir or get_root_dir()).expanduser()
    target = str(Path(directory).expanduser().resolve())
    cfg = load_config(root)
    existing = cfg.get("linked_projects")
    if not isinstance(existing, list):
        return False
    kept = [
        item
        for item in existing
        if isinstance(item, str) and str(Path(item).expanduser().resolve()) != target
    ]
    if len(kept) == len(existing):
        return False
    cfg["linked_projects"] = kept
    if cfg.get("active_external_dir") and str(Path(str(cfg["active_external_dir"])).expanduser().resolve()) == target:
        cfg["active_external_dir"] = None
    save_config(cfg, root_dir=root)
    return True


def init_external_project(
    directory: Path | str,
    root_dir: Path | None = None,
    add_gitignore: bool = False,
    include_snapshots_in_gitignore: bool = False,
) -> tuple[Workspace, list[str]]:
    """Initialize any local directory or Git repo as a standalone Rocin project and link it."""
    from rocin.core.binder import Binder
    from rocin.core.workspace import Workspace, get_root_dir

    root = (root_dir or get_root_dir()).expanduser()
    raw = Path(directory).expanduser()
    if raw.is_symlink():
        raise ValueError(f"Refusing to initialize symlinked directory: {raw}")
    raw.mkdir(parents=True, exist_ok=True)
    ws = Workspace(root_dir=root, base_dir=raw)
    ws.init()
    binder = Binder(ws)
    binder.save()
    link_external_project(ws.base_dir, root_dir=root)
    added_ignores: list[str] = []
    if add_gitignore:
        added_ignores = ensure_rocin_gitignore(
            ws.base_dir,
            include_snapshots=include_snapshots_in_gitignore,
        )
    return ws, added_ignores


def get_workspace(
    project: str | None = None,
    root_dir: Path | None = None,
    base_dir: Path | None = None,
) -> Workspace:
    from rocin.core.workspace import Workspace, get_root_dir

    root = (root_dir or get_root_dir()).expanduser()
    if base_dir is not None:
        return Workspace(root_dir=root, base_dir=base_dir)
    if project:
        clean = project.strip().lower()
        if clean in {"global", "default"}:
            return Workspace(root_dir=root, project=None)
        valid, err = validate_project_name(clean)
        if err or valid is None:
            raise ValueError(err or f"Invalid project name '{project}'.")
        return Workspace(root_dir=root, project=valid)
    return Workspace(root_dir=root, project=None)
