"""Workspace, storage settings, note parse cache, and note CRUD."""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from rocin.core import trash as _trash
from rocin.core.config import (
    DEFAULT_CONFIG,
    DEFAULT_ROOT_DIR,
    ICLOUD_DOCS_DIR,
    LOCAL_FALLBACK_ROOT_DIR,
    LOCAL_SETTINGS_PATH,
    STORAGE_MODES,
    describe_storage_root,
    get_root_dir,
    get_settings_path,
    load_config,
    load_local_settings,
    save_config,
    save_local_settings,
    set_storage_root,
)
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
)
from rocin.core.io_utils import (
    atomic_write_text,
    count_words,
    ensure_no_symlink_components,
    format_bytes,
    friendly_display_path,
    short_home_path,
    slugify,
)
from rocin.core.projects import (
    create_project,
    detect_cwd_project,
    ensure_rocin_gitignore,
    get_workspace,
    init_external_project,
    is_rocin_project_dir,
    link_external_project,
    list_linked_projects,
    list_projects,
    looks_like_path,
    unlink_external_project,
    validate_project_name,
)
from rocin.core.templates import (
    BUILTIN_DIRS,
    DEFAULT_SCENE_TEMPLATE,
    DEFAULT_TEMPLATES,
    DIR_TO_KIND,
    NAME_RE,
    PROJECT_BUILTIN_DIRS,
    RESERVED_NON_NOTE_DIRS,
    RESERVED_TEMPLATE_NAMES,
    create_papyrus_type_files,
    default_custom_template,
    normalize_template_name,
    validate_template_name,
)
from rocin.core.trash import TrashedNote

MAX_NOTE_BYTES = 5 * 1024 * 1024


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
    load_error: str | None = None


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
        self._schema_cache: tuple[tuple[tuple[str, int, int], ...], dict[str, Any]] | None = None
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

    @property
    def exports_dir(self) -> Path:
        return self.base_dir / "exports"

    @property
    def draft_dir(self) -> Path:
        return self.base_dir / ("draft" if self.is_project else "entries")

    def invalidate_cache(self, path: Path | None = None) -> None:
        """Invalidate one cached note or the entire note & schema caches."""
        if path is None:
            self._note_cache.clear()
            self._schema_cache = None
            return
        self._note_cache.pop(path.resolve(), None)

    def invalidate_schema_cache(self) -> None:
        """Invalidate workspace-scoped schema discovery cache."""
        self._schema_cache = None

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
        found: list[tuple[str, Path]] = []
        for entry in sorted(self.base_dir.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_symlink() or not entry.is_dir():
                continue
            if entry.name.startswith(".") or entry.name in RESERVED_NON_NOTE_DIRS:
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
                    meta=copy.deepcopy(c_note.meta),
                    body=c_note.body,
                    content=c_note.content,
                    mtime=c_note.mtime,
                    word_count=c_note.word_count,
                    evicted=False,
                    load_error=None,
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
                load_error=f"oversized ({st.st_size} bytes > {MAX_NOTE_BYTES})",
            )
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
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
                load_error=f"unreadable: {exc}",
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
            load_error=None,
        )
        self._note_cache[resolved] = (st.st_mtime_ns, st.st_size, resolved_kind, note)
        return Note(
            kind=note.kind,
            path=note.path,
            rel_path=note.rel_path,
            title=note.title,
            tags=list(note.tags),
            meta=copy.deepcopy(note.meta),
            body=note.body,
            content=note.content,
            mtime=note.mtime,
            word_count=note.word_count,
            evicted=False,
            load_error=None,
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
        return create_papyrus_type_files(self, raw_name, fields=fields, scope=scope)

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
        meta, body, _ = parse_document(raw, strict=True)
        old_title = extract_title(meta, body, resolved.stem)

        if "name" in meta and "title" not in meta:
            meta["name"] = clean
        else:
            meta["title"] = clean

        lines = body.splitlines(keepends=True)
        for idx, line in enumerate(lines):
            if not line.strip():
                continue
            if line.strip() == f"# {old_title}":
                newline = "\n" if line.endswith("\n") else ""
                lines[idx] = f"# {clean}{newline}"
            break
        new_body = "".join(lines)

        updated = dump_document(meta, new_body, include_empty_frontmatter=True)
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
        meta, body, has_fm = parse_document(raw, strict=True)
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

    # --- Trash & Recovery (delegated to rocin.core.trash) ---
    def _load_trash_manifest(self) -> dict[str, dict[str, Any]]:
        return _trash.load_trash_manifest(self)

    def _save_trash_manifest(self, items: dict[str, dict[str, Any]]) -> None:
        _trash.save_trash_manifest(self, items)

    def _resolve_trash_file(self, trashed_name: str) -> Path:
        return _trash.resolve_trash_file(self, trashed_name)

    def trash_note(self, path: Path, in_draft_binder: bool = False) -> Path:
        return _trash.trash_note(self, path, in_draft_binder=in_draft_binder)

    def list_trash(self) -> list[TrashedNote]:
        return _trash.list_trash(self)

    def restore_trashed_note(self, trashed_name: str, binder: Any = None) -> Path:
        return _trash.restore_trashed_note(self, trashed_name, binder=binder)

    def delete_trashed_note(self, trashed_name: str) -> None:
        _trash.delete_trashed_note(self, trashed_name)

    def empty_trash(self, older_than_days: int | None = None) -> tuple[int, int]:
        return _trash.empty_trash(self, older_than_days=older_than_days)

    def trash_summary(self) -> tuple[int, int, int]:
        return _trash.trash_summary(self)

    def apply_trash_retention(self, retention_days: int | None = None) -> tuple[int, int]:
        return _trash.apply_trash_retention(self, retention_days=retention_days)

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


__all__ = [
    "BUILTIN_DIRS",
    "DEFAULT_CONFIG",
    "DEFAULT_ROOT_DIR",
    "DEFAULT_SCENE_TEMPLATE",
    "DEFAULT_TEMPLATES",
    "DIR_TO_KIND",
    "ICLOUD_DOCS_DIR",
    "LOCAL_FALLBACK_ROOT_DIR",
    "LOCAL_SETTINGS_PATH",
    "MAX_NOTE_BYTES",
    "NAME_RE",
    "PROJECT_BUILTIN_DIRS",
    "RESERVED_NON_NOTE_DIRS",
    "RESERVED_TEMPLATE_NAMES",
    "STORAGE_MODES",
    "Note",
    "TrashedNote",
    "Workspace",
    "atomic_write_text",
    "count_words",
    "create_papyrus_type_files",
    "create_project",
    "default_custom_template",
    "describe_storage_root",
    "detect_cwd_project",
    "ensure_no_symlink_components",
    "ensure_rocin_gitignore",
    "format_bytes",
    "friendly_display_path",
    "get_root_dir",
    "get_settings_path",
    "get_workspace",
    "init_external_project",
    "is_rocin_project_dir",
    "link_external_project",
    "list_linked_projects",
    "list_projects",
    "load_config",
    "load_local_settings",
    "looks_like_path",
    "normalize_template_name",
    "save_config",
    "save_local_settings",
    "set_storage_root",
    "short_home_path",
    "slugify",
    "unlink_external_project",
    "validate_project_name",
    "validate_template_name",
]
