"""Workspace, multi-project management, templates, and note CRUD."""

from __future__ import annotations

import os
import re
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from rocin.core.frontmatter import (
    dump_document,
    extract_tags,
    extract_title,
    inject_tags_into_rendered,
    parse_document,
    render_template,
    safe_load_yaml,
    sanitize_tag,
)
from rocin.core.icloud import (
    exists_or_evicted,
    find_evicted_markdown,
    icloud_placeholder_for,
    is_icloud_evicted,
    materialize_icloud_file,
    path_from_icloud_placeholder,
)

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

ICLOUD_DOCS_DIR = (
    Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
)
DEFAULT_ROOT_DIR = ICLOUD_DOCS_DIR / "Scribe"
LOCAL_FALLBACK_ROOT_DIR = Path.home() / "Rocin"
LOCAL_SETTINGS_PATH = Path.home() / ".config" / "rocin" / "settings.yaml"
STORAGE_MODES = ("auto", "icloud", "local", "custom")
MAX_NOTE_BYTES = 5 * 1024 * 1024
RESERVED_NON_NOTE_DIRS = frozenset({"templates", "schemas", "exports", "projects"})


def ensure_no_symlink_components(
    path: Path, root: Path, *, allow_root: bool = False
) -> Path:
    """Verify path has no symlink components under root and strictly stays inside root."""
    if root.is_symlink():
        raise ValueError(f"Refusing symlinked workspace root: {root}")
    if path.is_symlink():
        raise ValueError(f"Refusing to access symlink: {path}")

    root_resolved = root.resolve()
    rel: Path | None = None
    for base in (root, root_resolved):
        try:
            rel = path.relative_to(base)
            walk_base = base
            break
        except ValueError:
            continue

    if rel is not None:
        current = walk_base
        for part in rel.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"Refusing path through symlinked directory: {current}")

    resolved = path.resolve()
    if allow_root and resolved == root_resolved:
        return resolved
    if root_resolved not in resolved.parents:
        raise ValueError(f"Refusing to access path outside root ({root_resolved}): {resolved}")
    return resolved

BUILTIN_DIRS = {
    "entry": "entries",
    "character": "characters",
    "timeline": "timelines",
}
PROJECT_BUILTIN_DIRS = {
    "scene": "draft",
    "entry": "draft",
    "character": "characters",
    "timeline": "timelines",
}
DIR_TO_KIND = {
    "entries": "entry",
    "draft": "scene",
    "characters": "character",
    "timelines": "timeline",
}
RESERVED_TEMPLATE_NAMES = {
    "templates",
    "entries",
    "characters",
    "timelines",
    "projects",
    "draft",
    "exports",
    "schemas",
}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

DEFAULT_CONFIG: dict[str, Any] = {
    "active_project": None,
    "active_external_dir": None,
    "linked_projects": [],
    "theme": "paper",
    "help_level": 1,
    "column_width": 78,
    "typewriter_scroll": False,
    "show_frontmatter": False,
    "show_papyrus_hud": True,
    "show_binder": True,
    "show_reference": False,
    "trash_retention_days": 0,
    "onboarded": False,
}

DEFAULT_TEMPLATES = {
    "entry.md": """---
title: "{{TITLE}}"
date: {{DATE}}
tags: :entry
---

# {{TITLE}}

""",
    "character.md": """---
type: character
name: "{{TITLE}}"
created: {{DATE}}
tags: :character
---

# {{TITLE}}

- **Role / Archetype:** 
- **Appearance & Bearing:** 
- **Core Motivation:** 
- **Flaw / Tension:** 
- **Key Relationships:** 
- **Notes & Fragments:** 
""",
    "timeline.md": """---
type: timeline
title: "{{TITLE}}"
created: {{DATE}}
tags: :timeline
---

# {{TITLE}}

| Era / Date | Event | Location | Characters Involved | Notes |
| :--- | :--- | :--- | :--- | :--- |
| | | | | |
""",
}

DEFAULT_SCENE_TEMPLATE = """---
type: scene
title: "{{TITLE}}"
date: {{DATE}}
status: draft
tags: :scene
---

# {{TITLE}}

"""


def get_settings_path() -> Path:
    env_settings = os.environ.get("ROCIN_SETTINGS_FILE")
    if env_settings:
        return Path(env_settings).expanduser()
    return LOCAL_SETTINGS_PATH


def load_local_settings() -> dict[str, Any]:
    """Load machine-local storage preferences from ~/.config/rocin/settings.yaml."""
    settings: dict[str, Any] = {"storage_mode": "auto", "custom_root": None}
    path = get_settings_path()
    if path.is_symlink() or not path.exists() or yaml is None:
        return settings
    try:
        loaded = safe_load_yaml(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, yaml.YAMLError, ValueError, TypeError, RecursionError):
        return settings
    if isinstance(loaded, dict):
        mode = str(loaded.get("storage_mode") or "auto").strip().lower()
        if mode in STORAGE_MODES:
            settings["storage_mode"] = mode
        custom = loaded.get("custom_root")
        if isinstance(custom, str) and custom.strip():
            settings["custom_root"] = custom.strip()
    return settings


def save_local_settings(settings: dict[str, Any]) -> Path:
    """Persist machine-local storage preferences safely to ~/.config/rocin/settings.yaml."""
    path = get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "storage_mode": str(settings.get("storage_mode") or "auto").strip().lower(),
        "custom_root": settings.get("custom_root") or None,
    }
    if yaml is not None:
        dumped = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    else:
        dumped = f"storage_mode: {payload['storage_mode']}\n"
    atomic_write_text(path, dumped)
    return path


def set_storage_root(mode: str, custom_path: str | Path | None = None) -> Path:
    """Configure default workspace storage mode ('auto', 'icloud', 'local', or 'custom')."""
    clean_mode = mode.strip().lower()
    if clean_mode not in STORAGE_MODES:
        raise ValueError(f"Invalid storage mode '{mode}'. Choose from: {', '.join(STORAGE_MODES)}.")
    custom_str: str | None = None
    if clean_mode == "custom":
        if not custom_path or not str(custom_path).strip():
            raise ValueError("Custom storage mode requires a directory path.")
        candidate = Path(str(custom_path)).expanduser()
        if candidate.is_symlink():
            raise ValueError(f"Refusing symlink as custom storage root: {candidate}")
        custom_str = str(candidate.resolve())
    save_local_settings({"storage_mode": clean_mode, "custom_root": custom_str})
    return get_root_dir()


def get_root_dir() -> Path:
    env_dir = os.environ.get("ROCIN_DIR") or os.environ.get("SCRIBE_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    settings = load_local_settings()
    mode = settings.get("storage_mode", "auto")
    if mode == "local":
        return LOCAL_FALLBACK_ROOT_DIR
    if mode == "icloud":
        return DEFAULT_ROOT_DIR
    if mode == "custom" and settings.get("custom_root"):
        return Path(str(settings["custom_root"])).expanduser()
    if DEFAULT_ROOT_DIR.exists() or ICLOUD_DOCS_DIR.is_dir():
        return DEFAULT_ROOT_DIR
    return LOCAL_FALLBACK_ROOT_DIR


def describe_storage_root(root_dir: Path | None = None) -> str:
    """Return a friendly human-readable label for the active default storage root."""
    root = (root_dir or get_root_dir()).expanduser()
    text = str(root)
    env_override = bool(os.environ.get("ROCIN_DIR") or os.environ.get("SCRIBE_DIR"))
    marker = "/Library/Mobile Documents/com~apple~CloudDocs/"
    if marker in text:
        label = "iCloud Drive/" + text.split(marker, 1)[1]
    else:
        home = str(Path.home())
        label = "~" + text[len(home) :] if text.startswith(home) else text
    if env_override:
        return f"{label} (ROCIN_DIR)"
    mode = load_local_settings().get("storage_mode", "auto")
    if mode == "local":
        return f"{label} (local)"
    if mode == "custom":
        return f"{label} (custom)"
    return label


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
        # Never walk into world-writable sticky dirs (e.g. /tmp) or dirs owned by another user
        if bool(st.st_mode & stat.S_ISVTX) or bool(st.st_mode & stat.S_IWOTH):
            return None
        if hasattr(os, "getuid") and st.st_uid != os.getuid():
            return None
        if is_rocin_project_dir(current):
            return current
        if (current / ".git").exists():
            # Do not walk past the root of a non-Rocin Git repository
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


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return slug[:80] or "untitled"


def normalize_template_name(raw_name: str) -> str:
    name = raw_name.strip().lower()
    if name.endswith(".md"):
        name = name[:-3]
    return name


def validate_template_name(raw_name: str) -> tuple[str | None, str | None]:
    name = normalize_template_name(raw_name)
    if not name or not NAME_RE.match(name):
        return None, (
            f"Invalid template name '{raw_name}'. "
            "Use letters, numbers, hyphens, or underscores (starting with a letter or number)."
        )
    if name in RESERVED_TEMPLATE_NAMES:
        return None, f"Template name '{name}' is reserved."
    return name, None


def validate_project_name(raw_name: str) -> tuple[str | None, str | None]:
    name = raw_name.strip().lower()
    if not name or not NAME_RE.match(name):
        return None, (
            f"Invalid project name '{raw_name}'. "
            "Use letters, numbers, hyphens, or underscores (starting with a letter or number)."
        )
    if name in {"global", "default"}:
        return None, f"Project name '{name}' is reserved."
    return name, None


def default_custom_template(name: str) -> str:
    tag_value = f" {sanitize_tag(name)}" if name and name[0].isalpha() else ""
    return f"""---
type: {name}
title: "{{{{TITLE}}}}"
date: {{{{DATE}}}}
tags:{tag_value}
---

# {{{{TITLE}}}}

"""


def atomic_write_text(path: Path, content: str) -> None:
    """Crash-safe atomic write inside the target directory, refusing symlinks."""
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def count_words(text: str) -> int:
    return len(re.findall(r"\b\w+(?:['’-]\w+)*\b", text))


def load_config(root_dir: Path | None = None) -> dict[str, Any]:
    root = root_dir or get_root_dir()
    cfg_path = root / "config.yaml"
    config = dict(DEFAULT_CONFIG)
    if cfg_path.is_symlink():
        return config
    if is_icloud_evicted(cfg_path) and not materialize_icloud_file(cfg_path, timeout=2.0):
        return config
    if not cfg_path.exists():
        return config
    try:
        raw = cfg_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return config
    if yaml is not None:
        try:
            loaded = safe_load_yaml(raw)
            if isinstance(loaded, dict):
                config.update(loaded)
        except (yaml.YAMLError, ValueError, TypeError, RecursionError):
            pass
    return config


def save_config(config: dict[str, Any], root_dir: Path | None = None) -> Path:
    root = root_dir or get_root_dir()
    root.mkdir(parents=True, exist_ok=True)
    cfg_path = root / "config.yaml"
    if is_icloud_evicted(cfg_path) and not materialize_icloud_file(cfg_path, timeout=2.0):
        # Avoid creating a conflicting local file alongside an offloaded config.yaml
        return cfg_path
    if yaml is not None:
        dumped = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)
    else:
        dumped = "\n".join(f"{k}: {v}" for k, v in config.items()) + "\n"
    atomic_write_text(cfg_path, dumped)
    return cfg_path


@dataclass
class Note:
    kind: str
    path: Path
    rel_path: str
    title: str
    tags: list[str]
    meta: dict[str, Any]
    body: str
    content: str
    mtime: float
    word_count: int
    evicted: bool = False


@dataclass
class TrashedNote:
    trashed_name: str
    path: Path
    original_rel_path: str
    title: str
    kind: str
    trashed_at: str
    size_bytes: int
    in_draft_binder: bool = False
    evicted: bool = False

    @property
    def age_days(self) -> float:
        try:
            dt = datetime.fromisoformat(self.trashed_at)
            return max(0.0, (datetime.now() - dt).total_seconds() / 86400.0)
        except (ValueError, TypeError):
            try:
                mtime = self.path.stat().st_mtime
                return max(0.0, (datetime.now().timestamp() - mtime) / 86400.0)
            except OSError:
                return 0.0


class Workspace:
    """Represents the global Scribe/ workspace, a managed project, or any external directory/Git repo."""

    def __init__(
        self,
        root_dir: Path | None = None,
        project: str | None = None,
        base_dir: Path | None = None,
    ) -> None:
        self.root_dir = (root_dir or get_root_dir()).expanduser()
        self._note_cache: dict[Path, tuple[int, int, str, Note]] = {}
        self._cache_hits: int = 0
        self._cache_misses: int = 0
        self.is_external: bool = False
        self.external_path: Path | None = None
        if base_dir is not None:
            raw_base = Path(base_dir).expanduser()
            if raw_base.is_symlink():
                raise ValueError(f"Refusing to open symlinked directory: {raw_base}")
            resolved_base = raw_base.resolve()
            self.is_external = True
            self.external_path = resolved_base
            self.base_dir = resolved_base
            self.project: str | None = resolved_base.name or "workspace"
        elif project is not None:
            valid, err = validate_project_name(project)
            if err or valid is None:
                raise ValueError(err or f"Invalid project name '{project}'.")
            self.project = valid
            self.base_dir = self.root_dir / "projects" / valid
        else:
            self.project = None
            self.base_dir = self.root_dir

    @property
    def name(self) -> str:
        return self.project or "global"

    @property
    def is_project(self) -> bool:
        return self.is_external or self.project is not None

    @property
    def is_git_repo(self) -> bool:
        return (self.base_dir / ".git").exists()

    @property
    def global_templates_dir(self) -> Path:
        return self.root_dir / "templates"

    @property
    def templates_dir(self) -> Path:
        return self.base_dir / "templates"

    @property
    def scratchpad(self) -> Path:
        return self.base_dir / "scratchpad.md"

    @property
    def binder_path(self) -> Path:
        return self.base_dir / "binder.yaml"

    @property
    def snapshots_dir(self) -> Path:
        return self.base_dir / ".snapshots"

    @property
    def trash_dir(self) -> Path:
        return self.base_dir / ".trash"

    @property
    def trash_manifest_path(self) -> Path:
        return self.trash_dir / "manifest.yaml"

    def invalidate_cache(self, path: Path | None = None) -> None:
        """Invalidate one cached note or the entire note parse cache."""
        if path is None:
            self._note_cache.clear()
            return
        self._note_cache.pop(path.resolve(), None)

    @property
    def exports_dir(self) -> Path:
        return self.base_dir / "exports"

    @property
    def draft_dir(self) -> Path:
        return self.base_dir / ("draft" if self.is_project else "entries")

    def init(self) -> None:
        """Ensure root templates and workspace directories exist without clobbering .icloud stubs or symlinks."""
        self.root_dir.mkdir(parents=True, exist_ok=True)
        if not self.global_templates_dir.is_symlink():
            self.global_templates_dir.mkdir(parents=True, exist_ok=True)
            for name, content in DEFAULT_TEMPLATES.items():
                tpl_path = self.global_templates_dir / name
                if not tpl_path.is_symlink() and not exists_or_evicted(tpl_path):
                    atomic_write_text(tpl_path, content)

        self.base_dir.mkdir(parents=True, exist_ok=True)
        if self.is_project:
            for dirname in ("draft", "characters", "timelines"):
                sub = self.base_dir / dirname
                if not sub.is_symlink():
                    sub.mkdir(parents=True, exist_ok=True)
            if not self.global_templates_dir.is_symlink():
                scene_tpl = self.global_templates_dir / "scene.md"
                if not scene_tpl.is_symlink() and not exists_or_evicted(scene_tpl):
                    atomic_write_text(scene_tpl, DEFAULT_SCENE_TEMPLATE)
        else:
            for dirname in BUILTIN_DIRS.values():
                sub = self.base_dir / dirname
                if not sub.is_symlink():
                    sub.mkdir(parents=True, exist_ok=True)

        if not self.scratchpad.is_symlink() and not exists_or_evicted(self.scratchpad):
            atomic_write_text(self.scratchpad, "# Scratchpad\n\n")

    def ensure_inside_workspace(self, path: Path, allow_global_templates: bool = False) -> Path:
        try:
            return ensure_no_symlink_components(path, self.base_dir, allow_root=False)
        except ValueError:
            if not allow_global_templates:
                raise
        for global_dir in (self.global_templates_dir, self.root_dir / "schemas"):
            try:
                return ensure_no_symlink_components(path, global_dir, allow_root=False)
            except ValueError:
                continue
        raise ValueError(f"Refusing to access path outside workspace: {path}")

    def get_kind_dir(self, kind: str) -> Path:
        mapping = PROJECT_BUILTIN_DIRS if self.is_project else BUILTIN_DIRS
        dirname = mapping.get(kind, kind)
        target = self.base_dir / dirname
        ensure_no_symlink_components(target, self.base_dir, allow_root=False)
        return target

    def discover_templates(self) -> dict[str, Path]:
        """Discover templates from global templates/ plus project overrides (including .icloud stubs)."""
        templates: dict[str, Path] = {}
        search_dirs: list[tuple[Path, Path]] = [(self.global_templates_dir, self.root_dir)]
        if self.is_project and self.templates_dir.exists():
            search_dirs.append((self.templates_dir, self.base_dir))

        for directory, root in search_dirs:
            if not directory.exists() or directory.is_symlink():
                continue
            try:
                ensure_no_symlink_components(directory, root, allow_root=True)
            except ValueError:
                continue
            for path in sorted(directory.glob("*.md"), key=lambda p: p.name.lower()):
                if path.is_symlink() or not path.is_file():
                    continue
                name = path.stem.lower()
                if not NAME_RE.match(name) or name in RESERVED_TEMPLATE_NAMES:
                    continue
                templates[name] = path
            for logical in find_evicted_markdown(directory, recursive=False):
                name = logical.stem.lower()
                if not NAME_RE.match(name) or name in RESERVED_TEMPLATE_NAMES:
                    continue
                templates.setdefault(name, logical)
        return templates

    def iter_note_dirs(self) -> list[tuple[str, Path]]:
        if not self.base_dir.exists():
            return []
        skip = {"templates", "projects", "exports", "schemas"}
        found: list[tuple[str, Path]] = []
        for entry in sorted(self.base_dir.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_symlink() or not entry.is_dir():
                continue
            if entry.name.startswith(".") or entry.name in skip:
                continue
            kind = DIR_TO_KIND.get(entry.name, entry.name)
            found.append((kind, entry))
        return found

    def load_note(self, path: Path, kind: str | None = None) -> Note:
        resolved = path.resolve()
        try:
            rel_obj = resolved.relative_to(self.base_dir.resolve())
        except ValueError:
            rel_obj = resolved.relative_to(self.root_dir.resolve())
        rel = rel_obj.as_posix()
        resolved_kind = kind
        if resolved_kind is None:
            top = rel_obj.parts[0] if len(rel_obj.parts) > 1 else "note"
            resolved_kind = DIR_TO_KIND.get(top, top)

        if is_icloud_evicted(path):
            self._note_cache.pop(resolved, None)
            stub = icloud_placeholder_for(path)
            try:
                evicted_mtime = os.lstat(path).st_mtime if path.exists() else stub.stat().st_mtime
            except OSError:
                evicted_mtime = 0.0
            return Note(
                kind=resolved_kind,
                path=path,
                rel_path=rel,
                title=path.stem,
                tags=[],
                meta={},
                body="",
                content="",
                mtime=evicted_mtime,
                word_count=0,
                evicted=True,
            )

        st = path.stat()
        cached = self._note_cache.get(resolved)
        if cached is not None:
            c_mtime_ns, c_size, c_kind, c_note = cached
            if c_mtime_ns == st.st_mtime_ns and c_size == st.st_size and c_kind == resolved_kind:
                self._cache_hits += 1
                return Note(
                    kind=c_note.kind,
                    path=path,
                    rel_path=c_note.rel_path,
                    title=c_note.title,
                    tags=list(c_note.tags),
                    meta=dict(c_note.meta),
                    body=c_note.body,
                    content=c_note.content,
                    mtime=c_note.mtime,
                    word_count=c_note.word_count,
                    evicted=False,
                )

        self._cache_misses += 1
        if st.st_size > MAX_NOTE_BYTES:
            self._note_cache.pop(resolved, None)
            return Note(
                kind=resolved_kind,
                path=path,
                rel_path=rel,
                title=path.stem,
                tags=[],
                meta={},
                body="",
                content="",
                mtime=st.st_mtime,
                word_count=0,
                evicted=True,
            )
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            self._note_cache.pop(resolved, None)
            return Note(
                kind=resolved_kind,
                path=path,
                rel_path=rel,
                title=path.stem,
                tags=[],
                meta={},
                body="",
                content="",
                mtime=st.st_mtime,
                word_count=0,
                evicted=True,
            )
        meta, body, _ = parse_document(content)
        tags = extract_tags(content, meta=meta)
        title = extract_title(meta, body, path.stem)
        note = Note(
            kind=resolved_kind,
            path=path,
            rel_path=rel,
            title=title,
            tags=tags,
            meta=meta,
            body=body,
            content=content,
            mtime=st.st_mtime,
            word_count=count_words(body),
            evicted=False,
        )
        self._note_cache[resolved] = (st.st_mtime_ns, st.st_size, resolved_kind, note)
        return Note(
            kind=note.kind,
            path=note.path,
            rel_path=note.rel_path,
            title=note.title,
            tags=list(note.tags),
            meta=dict(note.meta),
            body=note.body,
            content=note.content,
            mtime=note.mtime,
            word_count=note.word_count,
            evicted=False,
        )

    def iter_notes(self) -> list[Note]:
        notes: list[Note] = []
        all_seen: set[Path] = set()
        for kind, directory in self.iter_note_dirs():
            seen: set[Path] = set()
            for path in sorted(directory.rglob("*.md")):
                if path.is_symlink() or not path.is_file():
                    continue
                if any(part.startswith(".") for part in path.relative_to(directory).parts):
                    continue
                resolved = path.resolve()
                seen.add(resolved)
                all_seen.add(resolved)
                notes.append(self.load_note(path, kind=kind))
            for logical in find_evicted_markdown(directory, recursive=True):
                if logical.resolve() not in seen:
                    notes.append(self.load_note(logical, kind=kind))
        # Prune deleted/trashed files from the in-memory parse cache
        for stale in [k for k in self._note_cache if k not in all_seen]:
            self._note_cache.pop(stale, None)
        return notes

    def unique_target_path(self, directory: Path, stem: str) -> Path:
        candidate = directory / f"{stem}.md"
        counter = 2
        while exists_or_evicted(candidate):
            candidate = directory / f"{stem}-{counter}.md"
            counter += 1
        return candidate

    def create_note(
        self,
        title: str,
        template: str | None = None,
        tags: list[str] | None = None,
        extra_meta: dict[str, Any] | None = None,
        extra_vars: dict[str, str] | None = None,
    ) -> Note:
        clean_title = " ".join(title.splitlines()).strip()
        if not clean_title:
            raise ValueError("Title cannot be empty.")

        templates = self.discover_templates()
        default_tpl = "scene" if (self.is_project and "scene" in templates) else "entry"
        raw_kind = template or default_tpl
        kind = normalize_template_name(raw_kind)
        if kind not in templates:
            available = ", ".join(sorted(templates)) or "(none)"
            raise KeyError(f"Unknown template '{raw_kind}'. Available templates: {available}.")

        tpl_path = templates[kind]
        if is_icloud_evicted(tpl_path) and not materialize_icloud_file(tpl_path):
            raise RuntimeError(
                f"Template '{kind}' is offloaded in iCloud ({icloud_placeholder_for(tpl_path).name}). "
                "Download it in Finder or connect to iCloud and try again."
            )
        template_text = tpl_path.read_text(encoding="utf-8")
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        stamp = now.strftime("%Y%m%d-%H%M")
        merged_vars = {
            "TIME": now.strftime("%H:%M"),
            "DATETIME": now.strftime("%Y-%m-%d %H:%M"),
            "SLUG": slugify(clean_title),
            "TYPE": kind,
        }
        if extra_vars:
            merged_vars.update(extra_vars)

        rendered = render_template(template_text, clean_title, today, extra_vars=merged_vars)
        if tags:
            rendered = inject_tags_into_rendered(rendered, tags)

        if extra_meta:
            meta, body, has_fm = parse_document(rendered)
            meta.update(extra_meta)
            rendered = dump_document(meta, body, include_empty_frontmatter=has_fm or bool(meta))

        target_dir = self.get_kind_dir(kind)
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = self.unique_target_path(target_dir, f"{stamp}-{slugify(clean_title)}")
        with target_path.open("x", encoding="utf-8") as handle:
            handle.write(rendered)

        return self.load_note(target_path, kind=kind)

    def create_papyrus_type(
        self,
        raw_name: str,
        fields: list[str] | None = None,
        scope: str = "project",
    ) -> tuple[Path, Path]:
        """Create a custom Papyrus type (template .md + matching UI schema .yaml)."""
        name, err = validate_template_name(raw_name)
        if err or name is None:
            raise ValueError(err or f"Invalid Papyrus type '{raw_name}'.")

        clean_scope = scope.strip().lower()
        use_project = self.is_project and clean_scope != "global"
        tpl_dir = self.templates_dir if use_project else self.global_templates_dir
        schema_dir = (self.base_dir / "schemas") if use_project else (self.root_dir / "schemas")
        target_root = self.base_dir if use_project else self.root_dir
        ensure_no_symlink_components(tpl_dir, target_root, allow_root=True)
        ensure_no_symlink_components(schema_dir, target_root, allow_root=True)

        tpl_path = tpl_dir / f"{name}.md"
        ensure_no_symlink_components(tpl_path, target_root, allow_root=False)
        if exists_or_evicted(tpl_path):
            raise FileExistsError(f"Papyrus type '{name}' already exists at {tpl_path.name}.")

        clean_fields: list[str] = []
        seen_fields: set[str] = set()
        reserved_keys = {"type", "title", "name", "date", "created", "tags", "status", "papyrus"}
        for raw_field in fields or []:
            key = re.sub(r"[^a-z0-9_-]+", "_", raw_field.strip().lower()).strip("_-")
            if key and key not in reserved_keys and key not in seen_fields:
                clean_fields.append(key)
                seen_fields.add(key)

        tag_value = f" {sanitize_tag(name)}" if name and name[0].isalpha() else ""
        fm_lines = [
            "---",
            f"type: {name}",
            'title: "{{TITLE}}"',
            "date: {{DATE}}",
            "status: draft",
            f"tags:{tag_value}",
        ]
        for key in clean_fields:
            fm_lines.append(f'{key}: ""')
        fm_lines.append("---")

        body_lines = ["", "# {{TITLE}}", ""]
        for key in clean_fields:
            pretty = key.replace("_", " ").replace("-", " ").title()
            body_lines.append(f"- **{pretty}:** ")
        if clean_fields:
            body_lines.append("")

        tpl_content = "\n".join(fm_lines + body_lines) + "\n"
        atomic_write_text(tpl_path, tpl_content)

        schema_path = schema_dir / f"{name}.yaml"
        if not exists_or_evicted(schema_path):
            pretty_kind = name.replace("_", " ").replace("-", " ").title()
            schema_data: dict[str, Any] = {
                "title": f"{pretty_kind} Properties",
                "fields": {
                    "status": {
                        "widget": "select",
                        "label": "Status",
                        "options": ["idea", "draft", "active", "canon"],
                        "default": "draft",
                    },
                },
                "papyrus": {
                    "title": f"{pretty_kind} Deck",
                    "widgets": ["status", *clean_fields[:4]],
                    "tables": [
                        {
                            "label": f"All {pretty_kind} Notes",
                            "query": f"TABLE title, status, word_count AS Words FROM {name} SORT title ASC",
                            "on_select": "open_reference",
                        }
                    ],
                    "actions": [
                        {
                            "key": "1",
                            "label": "Mark Canon",
                            "action": "set_field",
                            "field": "status",
                            "value": "canon",
                        },
                        {
                            "key": "2",
                            "label": "Snapshot",
                            "action": "snapshot",
                            "label_tag": "deck",
                        },
                    ],
                },
            }
            for key in clean_fields:
                schema_data["fields"][key] = {
                    "widget": "text",
                    "label": key.replace("_", " ").replace("-", " ").title(),
                }
            if yaml is not None:
                schema_text = yaml.safe_dump(schema_data, sort_keys=False, allow_unicode=True)
            else:
                schema_text = f"title: {pretty_kind} Properties\nfields: {{}}\n"
            atomic_write_text(schema_path, schema_text)

        return tpl_path, schema_path

    def save_note_text(self, path: Path, content: str) -> Note:
        resolved = self.ensure_inside_workspace(path)
        atomic_write_text(resolved, content)
        self.invalidate_cache(resolved)
        return self.load_note(resolved)

    def rename_note_title(self, path: Path, new_title: str) -> Note:
        """Update a note's YAML frontmatter title/name (and matching H1 heading) on disk."""
        clean = " ".join(new_title.splitlines()).strip()
        if not clean:
            raise ValueError("Title cannot be empty.")
        resolved = self.ensure_inside_workspace(path)
        if is_icloud_evicted(resolved) and not materialize_icloud_file(resolved):
            raise RuntimeError(f"'{resolved.name}' is offloaded in iCloud and cannot be renamed offline.")

        raw = resolved.read_text(encoding="utf-8", errors="replace")
        meta, body, has_fm = parse_document(raw)
        old_title = extract_title(meta, body, resolved.stem)

        if "name" in meta and "title" not in meta:
            meta["name"] = clean
        else:
            meta["title"] = clean

        # If the first non-empty line in the body matches `# <old_title>`, update it too
        lines = body.splitlines(keepends=True)
        for idx, line in enumerate(lines):
            if not line.strip():
                continue
            if line.strip() == f"# {old_title}":
                newline = "\n" if line.endswith("\n") else ""
                lines[idx] = f"# {clean}{newline}"
            break
        new_body = "".join(lines)

        updated = dump_document(meta, new_body, include_empty_frontmatter=has_fm or True)
        atomic_write_text(resolved, updated)
        self.invalidate_cache(resolved)
        return self.load_note(resolved)

    def update_note_fields(self, path: Path, updates: dict[str, Any]) -> Note:
        """Update arbitrary YAML frontmatter keys on a note atomically."""
        if not updates:
            return self.load_note(path)
        resolved = self.ensure_inside_workspace(path, allow_global_templates=False)
        if is_icloud_evicted(resolved) and not materialize_icloud_file(resolved):
            raise RuntimeError(f"'{resolved.name}' is offloaded in iCloud and cannot be edited offline.")

        raw = resolved.read_text(encoding="utf-8", errors="replace")
        meta, body, has_fm = parse_document(raw)
        for key, value in updates.items():
            clean_key = key.strip()
            if not clean_key:
                continue
            if value is None or value == "":
                meta.pop(clean_key, None)
            else:
                meta[clean_key] = value
        updated = dump_document(meta, body, include_empty_frontmatter=has_fm or bool(meta))
        atomic_write_text(resolved, updated)
        self.invalidate_cache(resolved)
        return self.load_note(resolved)

    def _load_trash_manifest(self) -> dict[str, dict[str, Any]]:
        try:
            ensure_no_symlink_components(self.trash_dir, self.base_dir, allow_root=False)
        except ValueError:
            return {}
        manifest_path = self.trash_manifest_path
        if manifest_path.is_symlink() or yaml is None:
            return {}
        if is_icloud_evicted(manifest_path) and not materialize_icloud_file(manifest_path, timeout=2.0):
            return {}
        if not manifest_path.exists():
            return {}
        try:
            loaded = safe_load_yaml(manifest_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, yaml.YAMLError, ValueError, TypeError, RecursionError):
            return {}
        if not isinstance(loaded, dict):
            return {}
        items = loaded.get("items")
        if not isinstance(items, dict):
            return {}
        return {str(k): v for k, v in items.items() if isinstance(v, dict)}

    def _save_trash_manifest(self, items: dict[str, dict[str, Any]]) -> None:
        ensure_no_symlink_components(self.trash_dir, self.base_dir, allow_root=False)
        manifest_path = self.trash_manifest_path
        if not items:
            if manifest_path.exists() and not manifest_path.is_symlink():
                manifest_path.unlink(missing_ok=True)
            return
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        if yaml is not None:
            dumped = yaml.safe_dump({"items": items}, sort_keys=False, allow_unicode=True)
        else:
            dumped = "items: {}\n"
        atomic_write_text(manifest_path, dumped)

    def _resolve_trash_file(self, trashed_name: str) -> Path:
        clean = trashed_name.strip()
        if not clean or "/" in clean or "\\" in clean or clean in {".", ".."} or "\x00" in clean:
            raise ValueError(f"Invalid trashed filename: '{trashed_name}'")
        ensure_no_symlink_components(self.trash_dir, self.base_dir, allow_root=False)
        candidate = self.trash_dir / clean
        ensure_no_symlink_components(candidate, self.trash_dir, allow_root=False)
        return candidate

    def trash_note(self, path: Path, in_draft_binder: bool = False) -> Path:
        """Safely archive a note into .trash/ with manifest metadata for 1-key recovery."""
        resolved = self.ensure_inside_workspace(path, allow_global_templates=False)
        if resolved == self.scratchpad.resolve():
            raise ValueError("Scratchpad cannot be trashed.")
        ensure_no_symlink_components(self.trash_dir, self.base_dir, allow_root=False)
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        trashed_at = datetime.now().isoformat(timespec="seconds")

        evicted = is_icloud_evicted(resolved)
        src = icloud_placeholder_for(resolved) if evicted else resolved
        if not src.exists():
            raise FileNotFoundError(f"File not found: {resolved}")

        try:
            rel_path = resolved.relative_to(self.base_dir.resolve()).as_posix()
        except ValueError:
            rel_path = resolved.name
        top = Path(rel_path).parts[0] if len(Path(rel_path).parts) > 1 else "draft"
        kind = DIR_TO_KIND.get(top, top)
        title = resolved.stem
        size_bytes = 0
        try:
            size_bytes = src.stat().st_size
        except OSError:
            size_bytes = 0
        if not evicted:
            try:
                note = self.load_note(resolved)
                title = note.title
                kind = note.kind
            except (OSError, ValueError):
                pass

        dest = self.trash_dir / f"{stamp}-{src.name}"
        counter = 2
        while dest.exists():
            dest = self.trash_dir / f"{stamp}-{counter}-{src.name}"
            counter += 1
        os.replace(src, dest)
        self.invalidate_cache(resolved)

        manifest = self._load_trash_manifest()
        manifest[dest.name] = {
            "original_rel_path": rel_path,
            "title": title,
            "kind": kind,
            "trashed_at": trashed_at,
            "size_bytes": size_bytes,
            "in_draft_binder": bool(in_draft_binder or top == "draft"),
        }
        self._save_trash_manifest(manifest)
        return dest

    def list_trash(self) -> list[TrashedNote]:
        """List all archived notes in .trash/ (newest first), including legacy files."""
        if not self.trash_dir.exists() or self.trash_dir.is_symlink():
            return []
        manifest = self._load_trash_manifest()
        entries: list[TrashedNote] = []
        seen_names: set[str] = set()

        for item in sorted(self.trash_dir.iterdir()):
            if item.is_symlink() or not item.is_file():
                continue
            if item.name == "manifest.yaml":
                continue
            evicted = False
            if item.name.startswith(".") and item.name.endswith(".icloud"):
                evicted = True
            elif item.suffix.lower() != ".md":
                continue
            elif is_icloud_evicted(item):
                evicted = True
            seen_names.add(item.name)
            meta = manifest.get(item.name, {})
            orig_rel = str(meta.get("original_rel_path") or "").strip()
            if not orig_rel:
                # Infer clean filename for legacy .trash/ files without manifest entry
                inferred_name = re.sub(r"^\d{8}-\d{6}(?:-\d+)?-", "", item.name)
                orig_rel = f"draft/{inferred_name}"
            title = str(meta.get("title") or "").strip()
            kind = str(meta.get("kind") or "").strip() or "note"
            if not title:
                if not evicted:
                    try:
                        raw = item.read_text(encoding="utf-8", errors="replace")
                        fm, body, _ = parse_document(raw)
                        title = extract_title(fm, body, item.stem)
                        if isinstance(fm.get("type"), str) and fm["type"].strip():
                            kind = fm["type"].strip().lower()
                    except OSError:
                        title = item.stem
                else:
                    title = item.stem
            trashed_at = str(meta.get("trashed_at") or "").strip()
            try:
                st = item.stat()
                size_bytes = int(meta.get("size_bytes") or st.st_size)
                if not trashed_at:
                    trashed_at = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
            except OSError:
                size_bytes = int(meta.get("size_bytes") or 0)
            entries.append(
                TrashedNote(
                    trashed_name=item.name,
                    path=item,
                    original_rel_path=orig_rel,
                    title=title,
                    kind=kind,
                    trashed_at=trashed_at,
                    size_bytes=size_bytes,
                    in_draft_binder=bool(meta.get("in_draft_binder", orig_rel.startswith("draft/"))),
                    evicted=evicted,
                )
            )

        entries.sort(key=lambda e: e.trashed_at, reverse=True)
        return entries

    @staticmethod
    def _is_safe_restore_rel_path(orig_rel: str) -> bool:
        if not orig_rel or "\x00" in orig_rel:
            return False
        candidate = Path(orig_rel)
        if candidate.is_absolute() or ".." in candidate.parts or len(candidate.parts) < 2:
            return False
        if candidate.parts[0].lower() in RESERVED_NON_NOTE_DIRS:
            return False
        if any(part.startswith(".") for part in candidate.parts[:-1]):
            return False
        leaf = candidate.name
        lower_leaf = leaf.lower()
        if lower_leaf.endswith(".md") and not leaf.startswith("."):
            return True
        if leaf.startswith(".") and lower_leaf.endswith(".md.icloud") and len(leaf) > len("..md.icloud"):
            return True
        return False

    def restore_trashed_note(self, trashed_name: str, binder: Any = None) -> Path:
        """Restore a trashed note back to its original folder (and Binder if Draft)."""
        src = self._resolve_trash_file(trashed_name)
        if not src.exists():
            raise FileNotFoundError(f"Trashed note not found: {trashed_name}")
        manifest = self._load_trash_manifest()
        info = manifest.get(src.name, {})

        orig_rel = str(info.get("original_rel_path") or "").strip()
        if not orig_rel:
            inferred = re.sub(r"^\d{8}-\d{6}(?:-\d+)?-", "", src.name)
            orig_rel = f"draft/{inferred}"

        if self._is_safe_restore_rel_path(orig_rel):
            rel_candidate = Path(orig_rel)
        else:
            raw_stem = Path(orig_rel).stem or src.stem
            safe_stem = slugify(raw_stem) if raw_stem else "restored-note"
            rel_candidate = Path("draft") / f"{safe_stem}.md"

        target = self.base_dir / rel_candidate
        # Validate no symlink traversal and strict workspace confinement BEFORE creating directories
        ensure_no_symlink_components(target, self.base_dir, allow_root=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        if exists_or_evicted(target):
            target = self.unique_target_path(target.parent, target.stem)
            ensure_no_symlink_components(target, self.base_dir, allow_root=False)

        os.replace(src, target)
        try:
            mode = stat.S_IMODE(target.stat().st_mode)
            if mode & 0o111:
                os.chmod(target, mode & ~0o111)
        except OSError:
            pass
        manifest.pop(src.name, None)
        self._save_trash_manifest(manifest)
        self.invalidate_cache(target)

        in_draft = bool(info.get("in_draft_binder", False)) or (
            target.parent.resolve() == self.draft_dir.resolve()
        )
        if in_draft and binder is not None:
            note_title = str(info.get("title") or target.stem)
            binder.add_file(target, title=note_title)
        return target

    def delete_trashed_note(self, trashed_name: str) -> None:
        """Permanently delete a single archived note strictly inside .trash/."""
        target = self._resolve_trash_file(trashed_name)
        if not target.exists():
            raise FileNotFoundError(f"Trashed note not found: {trashed_name}")
        target.unlink()
        manifest = self._load_trash_manifest()
        if target.name in manifest:
            manifest.pop(target.name, None)
            self._save_trash_manifest(manifest)

    def empty_trash(self, older_than_days: int | None = None) -> tuple[int, int]:
        """Permanently delete archived notes in .trash/ (all or older than N days)."""
        items = self.list_trash()
        if not items:
            return 0, 0
        manifest = self._load_trash_manifest()
        removed = 0
        freed_bytes = 0
        for item in items:
            if older_than_days is not None and item.age_days < float(older_than_days):
                continue
            target = self._resolve_trash_file(item.trashed_name)
            if target.exists():
                target.unlink()
                removed += 1
                freed_bytes += item.size_bytes
            manifest.pop(item.trashed_name, None)
        self._save_trash_manifest(manifest)
        return removed, freed_bytes

    def trash_summary(self) -> tuple[int, int, int]:
        """Return (total_count, total_bytes, count_older_than_30_days) for .trash/."""
        items = self.list_trash()
        total_bytes = sum(i.size_bytes for i in items)
        old_count = sum(1 for i in items if i.age_days >= 30.0)
        return len(items), total_bytes, old_count

    def apply_trash_retention(self, retention_days: int | None = None) -> tuple[int, int]:
        """Apply opt-in trash_retention_days policy (0 or None = manual, never deletes)."""
        days = retention_days
        if days is None:
            cfg = load_config(self.root_dir)
            try:
                days = int(cfg.get("trash_retention_days") or 0)
            except (ValueError, TypeError):
                days = 0
        if days <= 0:
            return 0, 0
        return self.empty_trash(older_than_days=days)

    def append_quick(self, note_text: str, tags: list[str] | None = None) -> Path:
        if self.scratchpad.is_symlink():
            raise ValueError(f"Refusing to append through symlink: {self.scratchpad}")
        if is_icloud_evicted(self.scratchpad) and not materialize_icloud_file(self.scratchpad):
            raise RuntimeError(
                f"{self.scratchpad.name} is offloaded in iCloud. Download it before appending."
            )
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        clean_tags = [t for t in (sanitize_tag(raw) for raw in (tags or [])) if t]
        tags_str = " ".join(clean_tags)
        lines = note_text.strip().splitlines()
        formatted_text = "\n  ".join(lines) if lines else note_text.strip()
        line = f"- **[{now}]** {formatted_text}" + (f" `{tags_str}`" if tags_str else "") + "\n"
        self.scratchpad.parent.mkdir(parents=True, exist_ok=True)
        needs_leading_newline = False
        if self.scratchpad.exists() and self.scratchpad.stat().st_size > 0:
            with self.scratchpad.open("rb") as rf:
                rf.seek(-1, os.SEEK_END)
                needs_leading_newline = rf.read(1) != b"\n"
        prefix = "\n" if needs_leading_newline else ""
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.scratchpad, flags, 0o644)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(prefix + line)
            handle.flush()
            os.fsync(handle.fileno())
        return self.scratchpad


def list_projects(root_dir: Path | None = None) -> list[str]:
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
