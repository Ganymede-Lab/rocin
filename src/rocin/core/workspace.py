"""Workspace, multi-project management, templates, and note CRUD."""

from __future__ import annotations

import os
import re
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
    "theme": "paper",
    "help_level": 1,
    "column_width": 78,
    "typewriter_scroll": False,
    "show_frontmatter": False,
    "show_papyrus_hud": True,
    "show_binder": True,
    "show_reference": False,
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


def get_root_dir() -> Path:
    env_dir = os.environ.get("ROCIN_DIR") or os.environ.get("SCRIBE_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    if DEFAULT_ROOT_DIR.exists() or ICLOUD_DOCS_DIR.is_dir():
        return DEFAULT_ROOT_DIR
    return LOCAL_FALLBACK_ROOT_DIR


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
    if is_icloud_evicted(cfg_path):
        materialize_icloud_file(cfg_path, timeout=2.0)
    if not cfg_path.exists():
        return config
    raw = cfg_path.read_text(encoding="utf-8", errors="replace")
    if yaml is not None:
        try:
            loaded = yaml.safe_load(raw)
            if isinstance(loaded, dict):
                config.update(loaded)
        except Exception:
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


class Workspace:
    """Represents either the global Scribe/ workspace or a specific project."""

    def __init__(self, root_dir: Path | None = None, project: str | None = None) -> None:
        self.root_dir = (root_dir or get_root_dir()).expanduser()
        if project is not None:
            valid, err = validate_project_name(project)
            if err or valid is None:
                raise ValueError(err or f"Invalid project name '{project}'.")
            self.project: str | None = valid
            self.base_dir = self.root_dir / "projects" / valid
        else:
            self.project = None
            self.base_dir = self.root_dir

    @property
    def name(self) -> str:
        return self.project or "global"

    @property
    def is_project(self) -> bool:
        return self.project is not None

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
    def exports_dir(self) -> Path:
        return self.base_dir / "exports"

    @property
    def draft_dir(self) -> Path:
        return self.base_dir / ("draft" if self.is_project else "entries")

    def init(self) -> None:
        """Ensure root templates and workspace directories exist without clobbering .icloud stubs."""
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.global_templates_dir.mkdir(parents=True, exist_ok=True)
        for name, content in DEFAULT_TEMPLATES.items():
            tpl_path = self.global_templates_dir / name
            if not exists_or_evicted(tpl_path):
                tpl_path.write_text(content, encoding="utf-8")

        self.base_dir.mkdir(parents=True, exist_ok=True)
        if self.is_project:
            for dirname in ("draft", "characters", "timelines"):
                (self.base_dir / dirname).mkdir(parents=True, exist_ok=True)
            scene_tpl = self.global_templates_dir / "scene.md"
            if not exists_or_evicted(scene_tpl):
                scene_tpl.write_text(DEFAULT_SCENE_TEMPLATE, encoding="utf-8")
        else:
            for dirname in BUILTIN_DIRS.values():
                (self.base_dir / dirname).mkdir(parents=True, exist_ok=True)

        if not exists_or_evicted(self.scratchpad):
            self.scratchpad.write_text("# Scratchpad\n\n", encoding="utf-8")

    def ensure_inside_workspace(self, path: Path, allow_global_templates: bool = True) -> Path:
        if path.is_symlink():
            raise ValueError(f"Refusing to access symlink: {path}")
        resolved = path.resolve()
        base_resolved = self.base_dir.resolve()
        if resolved == base_resolved or base_resolved in resolved.parents:
            return resolved
        if allow_global_templates:
            for global_dir in (self.global_templates_dir, self.root_dir / "schemas"):
                g_resolved = global_dir.resolve()
                if resolved == g_resolved or g_resolved in resolved.parents:
                    return resolved
        raise ValueError(f"Refusing to access path outside workspace: {resolved}")

    def get_kind_dir(self, kind: str) -> Path:
        mapping = PROJECT_BUILTIN_DIRS if self.is_project else BUILTIN_DIRS
        dirname = mapping.get(kind, kind)
        target = self.base_dir / dirname
        base_resolved = self.base_dir.resolve()
        target_resolved = target.resolve()
        if base_resolved not in target_resolved.parents:
            raise ValueError(f"Refusing to use directory outside workspace: {target}")
        return target

    def discover_templates(self) -> dict[str, Path]:
        """Discover templates from global templates/ plus project overrides (including .icloud stubs)."""
        templates: dict[str, Path] = {}
        search_dirs = [self.global_templates_dir]
        if self.is_project and self.templates_dir.exists():
            search_dirs.append(self.templates_dir)

        for directory in search_dirs:
            if not directory.exists():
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
            stub = icloud_placeholder_for(path)
            return Note(
                kind=resolved_kind,
                path=path,
                rel_path=rel,
                title=path.stem,
                tags=[],
                meta={},
                body="",
                content="",
                mtime=stub.stat().st_mtime,
                word_count=0,
                evicted=True,
            )

        content = path.read_text(encoding="utf-8", errors="replace")
        meta, body, _ = parse_document(content)
        tags = extract_tags(content, meta=meta)
        title = extract_title(meta, body, path.stem)
        return Note(
            kind=resolved_kind,
            path=path,
            rel_path=rel,
            title=title,
            tags=tags,
            meta=meta,
            body=body,
            content=content,
            mtime=path.stat().st_mtime,
            word_count=count_words(body),
            evicted=False,
        )

    def iter_notes(self) -> list[Note]:
        notes: list[Note] = []
        for kind, directory in self.iter_note_dirs():
            seen: set[Path] = set()
            for path in sorted(directory.rglob("*.md")):
                if path.is_symlink() or not path.is_file():
                    continue
                if any(part.startswith(".") for part in path.relative_to(directory).parts):
                    continue
                seen.add(path.resolve())
                notes.append(self.load_note(path, kind=kind))
            for logical in find_evicted_markdown(directory, recursive=True):
                if logical.resolve() not in seen:
                    notes.append(self.load_note(logical, kind=kind))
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

        tpl_path = tpl_dir / f"{name}.md"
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
        return self.load_note(resolved)

    def trash_note(self, path: Path) -> Path:
        """Safely archive a note into .trash/ inside the workspace instead of permanently deleting."""
        resolved = self.ensure_inside_workspace(path)
        if resolved == self.scratchpad.resolve():
            raise ValueError("Scratchpad cannot be trashed.")
        trash_dir = self.base_dir / ".trash"
        trash_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        src = resolved
        if is_icloud_evicted(resolved):
            src = icloud_placeholder_for(resolved)
        if not src.exists():
            raise FileNotFoundError(f"File not found: {resolved}")
        dest = trash_dir / f"{stamp}-{src.name}"
        counter = 2
        while dest.exists():
            dest = trash_dir / f"{stamp}-{counter}-{src.name}"
            counter += 1
        os.replace(src, dest)
        return dest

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
        with self.scratchpad.open("a", encoding="utf-8") as handle:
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


def get_workspace(project: str | None = None, root_dir: Path | None = None) -> Workspace:
    root = (root_dir or get_root_dir()).expanduser()
    if project:
        clean = project.strip().lower()
        if clean in {"global", "default"}:
            return Workspace(root_dir=root, project=None)
        valid, err = validate_project_name(clean)
        if err or valid is None:
            raise ValueError(err or f"Invalid project name '{project}'.")
        return Workspace(root_dir=root, project=valid)
    return Workspace(root_dir=root, project=None)
