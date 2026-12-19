"""Declarative YAML UI schemas, widget descriptors, and validation for Rocin."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rocin.core.frontmatter import safe_load_yaml
from rocin.core.icloud import exists_or_evicted, is_icloud_evicted, materialize_icloud_file
from rocin.core.workspace import (
    Note,
    Workspace,
    atomic_write_text,
    ensure_no_symlink_components,
    normalize_template_name,
    validate_template_name,
)


def _safe_int(value: Any, default: int) -> int:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        num = float(value)
        if not math.isfinite(num):
            return default
        return int(num)
    except (TypeError, ValueError, OverflowError):
        return default

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

ALLOWED_WIDGET_TYPES = {
    "text",
    "select",
    "toggle",
    "number",
    "rating",
    "progress",
    "link",
    "list",
}

BUILTIN_SCHEMAS: dict[str, dict[str, Any]] = {
    "scene": {
        "title": "Scene Properties",
        "fields": {
            "status": {
                "widget": "select",
                "label": "Status",
                "options": ["idea", "outline", "draft", "revise", "final"],
                "default": "draft",
            },
            "pov": {
                "widget": "link",
                "label": "POV Character",
                "source": "character",
            },
            "word_goal": {
                "widget": "progress",
                "label": "Word Goal",
                "step": 250,
                "default": 1500,
            },
            "tension": {
                "widget": "rating",
                "label": "Tension",
                "max": 5,
            },
            "canon": {
                "widget": "toggle",
                "label": "Canon Locked",
                "default": False,
            },
            "synopsis": {
                "widget": "text",
                "label": "Synopsis",
            },
        },
    },
    "entry": {
        "title": "Entry Properties",
        "fields": {
            "status": {
                "widget": "select",
                "label": "Status",
                "options": ["idea", "draft", "revise", "final"],
                "default": "draft",
            },
            "word_goal": {
                "widget": "progress",
                "label": "Word Goal",
                "step": 250,
            },
            "synopsis": {
                "widget": "text",
                "label": "Synopsis",
            },
        },
    },
    "character": {
        "title": "Character Properties",
        "fields": {
            "role": {
                "widget": "select",
                "label": "Role",
                "options": ["protagonist", "antagonist", "supporting", "minor", "mentioned"],
            },
            "status": {
                "widget": "select",
                "label": "Status",
                "options": ["alive", "missing", "deceased", "unknown"],
                "default": "alive",
            },
            "faction": {
                "widget": "text",
                "label": "Faction",
            },
            "arc_complete": {
                "widget": "toggle",
                "label": "Arc Complete",
                "default": False,
            },
        },
    },
    "timeline": {
        "title": "Timeline Properties",
        "fields": {
            "era": {
                "widget": "text",
                "label": "Era",
            },
            "status": {
                "widget": "select",
                "label": "Status",
                "options": ["draft", "verified", "canon"],
                "default": "draft",
            },
        },
    },
}


@dataclass
class FieldSpec:
    name: str
    widget: str = "text"
    label: str = ""
    options: list[str] = field(default_factory=list)
    source: str | None = None  # for widget == "link" (e.g. "character", "location", "*")
    default: Any = None
    max_value: int = 5  # for widget == "rating" (1-10) or widget == "progress" mode="value"
    step: int = 1  # for widget in ("number", "progress")
    required: bool = False
    mode: str = "words"  # for widget == "progress": "words" (live word count) or "value" (numeric meter)
    unit: str = ""  # optional suffix for value meters / numbers (e.g. "%", "passes")

    def display_label(self) -> str:
        return self.label or self.name.replace("_", " ").replace("-", " ").title()


@dataclass
class NoteSchema:
    kind: str
    title: str
    fields: list[FieldSpec]
    origin: str = "built-in"  # "built-in", "global", "project"
    path: Path | None = None
    papyrus: dict[str, Any] | None = None  # reserved for Phase C Papyrus pop-up definitions

    def field_map(self) -> dict[str, FieldSpec]:
        return {f.name: f for f in self.fields}


@dataclass
class ValidationIssue:
    note_path: Path
    note_title: str
    field: str
    message: str


def parse_field_spec(name: str, spec: Any) -> FieldSpec:
    """Parse a single YAML field/widget spec dict into a validated FieldSpec."""
    if not isinstance(spec, dict):
        return FieldSpec(name=name)
    widget = str(spec.get("widget") or spec.get("type") or "text").strip().lower()
    if widget not in ALLOWED_WIDGET_TYPES:
        widget = "text"
    raw_opts = spec.get("options")
    options = [str(o) for o in raw_opts] if isinstance(raw_opts, list) else []
    source = str(spec["source"]).strip().lower() if spec.get("source") else None
    raw_mode = str(spec.get("mode") or "words").strip().lower()
    mode = "value" if (widget == "progress" and raw_mode == "value") else "words"
    unit = str(spec.get("unit") or "").strip()
    if widget == "progress" and mode == "value":
        max_val = max(1, _safe_int(spec.get("max", 100), 100))
        default_step = 10 if max_val >= 20 else 1
    else:
        max_val = max(1, min(10, _safe_int(spec.get("max", 5), 5)))
        default_step = 250 if widget == "progress" else 1
    step = max(1, _safe_int(spec.get("step", default_step), default_step))
    return FieldSpec(
        name=name,
        widget=widget,
        label=str(spec.get("label") or ""),
        options=options,
        source=source,
        default=spec.get("default"),
        max_value=max_val,
        step=step,
        required=bool(spec.get("required", False)),
        mode=mode,
        unit=unit,
    )


def _parse_schema_dict(
    kind: str,
    raw_data: dict[str, Any],
    origin: str = "built-in",
    path: Path | None = None,
) -> NoteSchema:
    title = str(raw_data.get("title") or f"{kind.replace('-', ' ').title()} Properties")
    raw_fields = raw_data.get("fields")
    fields: list[FieldSpec] = []
    field_entries: list[tuple[str, Any]] = []
    if isinstance(raw_fields, dict):
        field_entries = [(str(k).strip(), v) for k, v in raw_fields.items()]
    elif isinstance(raw_fields, list):
        for item in raw_fields:
            if isinstance(item, dict):
                fname = str(item.get("key") or item.get("name") or item.get("field") or "").strip()
                if fname:
                    field_entries.append((fname, item))
            elif isinstance(item, str) and item.strip():
                field_entries.append((item.strip(), {}))

    for clean_name, spec in field_entries:
        if clean_name:
            fields.append(parse_field_spec(clean_name, spec))
    papyrus = raw_data.get("papyrus") if isinstance(raw_data.get("papyrus"), dict) else None
    return NoteSchema(
        kind=kind,
        title=title,
        fields=fields,
        origin=origin,
        path=path,
        papyrus=papyrus,
    )


def _load_yaml_file(path: Path) -> dict[str, Any] | None:
    if path.is_symlink():
        return None
    if is_icloud_evicted(path) and not materialize_icloud_file(path, timeout=2.0):
        return None
    if not path.exists() or yaml is None:
        return None
    try:
        loaded = safe_load_yaml(path.read_text(encoding="utf-8", errors="replace"))
        return loaded if isinstance(loaded, dict) else None
    except (OSError, yaml.YAMLError, ValueError, TypeError, RecursionError):
        return None


def global_schemas_dir(workspace: Workspace) -> Path:
    return workspace.root_dir / "schemas"


def project_schemas_dir(workspace: Workspace) -> Path:
    return workspace.base_dir / "schemas"


_SCHEMA_CACHE: dict[tuple[Path, Path], tuple[tuple[tuple[str, int, int], ...], dict[str, NoteSchema]]] = {}


def discover_schemas(workspace: Workspace) -> dict[str, NoteSchema]:
    """Discover schemas from built-ins, global schemas/, and project schemas/ overrides (mtime-cached)."""
    layers: list[tuple[str, Path, Path]] = [("global", global_schemas_dir(workspace), workspace.root_dir)]
    if workspace.is_project:
        layers.append(("project", project_schemas_dir(workspace), workspace.base_dir))

    signature_parts: list[tuple[str, int, int]] = []
    valid_files: list[tuple[str, Path]] = []
    for origin, directory, root in layers:
        if not directory.exists() or directory.is_symlink():
            continue
        try:
            ensure_no_symlink_components(directory, root, allow_root=True)
        except ValueError:
            continue
        for ext in ("*.yaml", "*.yml"):
            for path in sorted(directory.glob(ext), key=lambda p: p.name.lower()):
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    st = path.stat()
                    signature_parts.append((str(path), st.st_mtime_ns, st.st_size))
                    valid_files.append((origin, path))
                except OSError:
                    continue

    cache_key = (workspace.root_dir.resolve(), workspace.base_dir.resolve())
    sig = tuple(signature_parts)
    cached = _SCHEMA_CACHE.get(cache_key)
    if cached is not None and cached[0] == sig:
        return dict(cached[1])

    schemas: dict[str, NoteSchema] = {
        kind: _parse_schema_dict(kind, data, origin="built-in", path=None)
        for kind, data in BUILTIN_SCHEMAS.items()
    }
    for origin, path in valid_files:
        kind = normalize_template_name(path.stem)
        data = _load_yaml_file(path)
        if data is not None:
            schemas[kind] = _parse_schema_dict(kind, data, origin=origin, path=path)

    _SCHEMA_CACHE[cache_key] = (sig, schemas)
    return dict(schemas)


def resolve_schema_for_note(workspace: Workspace, note: Note) -> NoteSchema:
    """Resolve the active NoteSchema for a given note based on meta['type'] or note.kind."""
    schemas = discover_schemas(workspace)
    explicit_type = note.meta.get("type")
    if isinstance(explicit_type, str) and explicit_type.strip():
        key = normalize_template_name(explicit_type)
        if key in schemas:
            return schemas[key]
    kind_key = normalize_template_name(note.kind)
    if kind_key in schemas:
        return schemas[kind_key]
    return NoteSchema(
        kind=kind_key,
        title=f"{kind_key.replace('-', ' ').title()} Properties",
        fields=[],
        origin="auto",
    )


def resolve_link_options(workspace: Workspace, source: str | None) -> list[str]:
    """Return sorted titles of notes matching a `link` field's source kind (or all notes)."""
    notes = workspace.iter_notes()
    src = (source or "*").strip().lower()
    titles: set[str] = set()
    for note in notes:
        if src in ("*", "all") or note.kind.lower() == src:
            titles.add(note.title)
    return sorted(titles, key=str.lower)


def default_schema_yaml(kind: str) -> str:
    """Generate starter YAML for a new or materialized schema file."""
    data = BUILTIN_SCHEMAS.get(kind) or {
        "title": f"{kind.replace('-', ' ').title()} Properties",
        "fields": {
            "status": {
                "widget": "select",
                "label": "Status",
                "options": ["draft", "revise", "final"],
                "default": "draft",
            },
            "notes": {
                "widget": "text",
                "label": "Summary",
            },
        },
    }
    if yaml is not None:
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    return f"title: {kind.title()} Properties\nfields: {{}}\n"


def create_schema_file(workspace: Workspace, raw_kind: str, overwrite: bool = False) -> Path:
    kind, err = validate_template_name(raw_kind)
    if err or kind is None:
        raise ValueError(err or f"Invalid schema kind '{raw_kind}'.")
    target_dir = project_schemas_dir(workspace) if workspace.is_project else global_schemas_dir(workspace)
    target_root = workspace.base_dir if workspace.is_project else workspace.root_dir
    ensure_no_symlink_components(target_dir, target_root, allow_root=True)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{kind}.yaml"
    ensure_no_symlink_components(path, target_root, allow_root=False)
    if not overwrite and exists_or_evicted(path):
        raise FileExistsError(f"Schema '{kind}' already exists at {path}.")
    atomic_write_text(path, default_schema_yaml(kind))
    return path


def format_widget_value(
    spec: FieldSpec,
    value: Any,
    word_count: int = 0,
) -> str:
    """Render a compact, readable terminal representation of a YAML widget value."""
    w = spec.widget
    if w == "toggle":
        flag = bool(value) if value is not None else False
        return "[x] yes" if flag else "[ ] no"

    if w == "rating":
        num = max(0, min(spec.max_value, _safe_int(value, 0)))
        stars = "★" * num + "☆" * (spec.max_value - num)
        return f"{stars} ({num}/{spec.max_value})"

    if w == "progress":
        if spec.mode == "value":
            if value in (None, ""):
                return f"[░░░░░░░░░░]   0% (0/{spec.max_value:,}{' ' + spec.unit if spec.unit and spec.unit != '%' else ('%' if spec.unit == '%' else '')})"
            cur = max(0, min(spec.max_value, _safe_int(value, 0)))
            pct = min(100, int((cur / spec.max_value) * 100)) if spec.max_value > 0 else 0
            filled = round(pct / 10)
            bar = "█" * filled + "░" * (10 - filled)
            if spec.unit == "%":
                return f"[{bar}] {pct:3d}%"
            suffix = f" {spec.unit}" if spec.unit else ""
            return f"[{bar}] {pct:3d}% ({cur:,}/{spec.max_value:,}{suffix})"

        goal = _safe_int(value, 0)
        if goal <= 0:
            return f"(no goal set · {word_count:,}w)"
        pct = min(100, int((word_count / goal) * 100))
        filled = round(pct / 10)
        bar = "█" * filled + "░" * (10 - filled)
        return f"[{bar}] {pct:3d}% ({word_count:,}/{goal:,}w)"

    if w == "select":
        text = str(value) if value not in (None, "") else "(unset)"
        return f"◂ {text} ▸"

    if w == "link":
        text = str(value) if value not in (None, "") else "(unlinked)"
        return f"◂ {text} ▸"

    if w == "list":
        if isinstance(value, list):
            return ", ".join(str(x) for x in value) if value else "(empty)"
        return str(value) if value not in (None, "") else "(empty)"

    if w == "number":
        return str(value) if value not in (None, "") else "(unset)"

    return str(value) if value not in (None, "") else "(unset)"


def cycle_widget_value(
    spec: FieldSpec,
    current: Any,
    delta: int,
    workspace: Workspace,
) -> Any:
    """Step a widget value backward (delta < 0) or forward (delta > 0) for keyboard UX."""
    w = spec.widget
    if w == "toggle":
        return not bool(current)

    if w == "rating":
        num = _safe_int(current, 0)
        return max(0, min(spec.max_value, num + (1 if delta >= 0 else -1)))

    if w in ("number", "progress"):
        default_num = _safe_int(spec.default, 0)
        base = _safe_int(current, default_num) if current not in (None, "") else default_num
        next_val = base + (spec.step if delta >= 0 else -spec.step)
        if w == "progress":
            if spec.mode == "value":
                return max(0, min(spec.max_value, next_val))
            return max(0, next_val)
        return next_val

    if w == "select":
        opts = spec.options
        if not opts:
            return current
        cur_str = str(current) if current is not None else ""
        low_opts = [o.lower() for o in opts]
        if cur_str.lower() in low_opts:
            idx = low_opts.index(cur_str.lower())
            return opts[(idx + (1 if delta >= 0 else -1)) % len(opts)]
        return opts[0] if delta >= 0 else opts[-1]

    if w == "link":
        opts = resolve_link_options(workspace, spec.source)
        if not opts:
            return current
        cur_str = str(current) if current is not None else ""
        low_opts = [o.lower() for o in opts]
        if cur_str.lower() in low_opts:
            idx = low_opts.index(cur_str.lower())
            return opts[(idx + (1 if delta >= 0 else -1)) % len(opts)]
        return opts[0] if delta >= 0 else opts[-1]

    return current


def validate_workspace_schemas(
    workspace: Workspace,
    kind_filter: str | None = None,
) -> list[ValidationIssue]:
    """Validate notes against their resolved schemas (select options, link targets, types, required)."""
    issues: list[ValidationIssue] = []
    link_cache: dict[str, set[str]] = {}
    filter_norm = normalize_template_name(kind_filter) if kind_filter else None

    for note in workspace.iter_notes():
        if note.evicted:
            continue
        schema = resolve_schema_for_note(workspace, note)
        if filter_norm and schema.kind != filter_norm and note.kind.lower() != filter_norm:
            continue
        for spec in schema.fields:
            val = note.meta.get(spec.name)
            if val is None or val == "":
                if spec.required:
                    issues.append(
                        ValidationIssue(note.path, note.title, spec.name, "Required field is missing.")
                    )
                continue

            if spec.widget == "select" and spec.options:
                allowed = {o.lower() for o in spec.options}
                if str(val).strip().lower() not in allowed:
                    issues.append(
                        ValidationIssue(
                            note.path,
                            note.title,
                            spec.name,
                            f"Value '{val}' not in allowed options: {', '.join(spec.options)}.",
                        )
                    )
            elif spec.widget == "toggle" and not isinstance(val, bool):
                issues.append(
                    ValidationIssue(
                        note.path,
                        note.title,
                        spec.name,
                        f"Expected boolean true/false, got '{val}'.",
                    )
                )
            elif spec.widget in ("number", "progress", "rating"):
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    try:
                        float(str(val))
                    except ValueError:
                        issues.append(
                            ValidationIssue(
                                note.path,
                                note.title,
                                spec.name,
                                f"Expected numeric value, got '{val}'.",
                            )
                        )
                        continue
                if spec.widget == "rating" and not (0 <= float(val) <= spec.max_value):
                    issues.append(
                        ValidationIssue(
                            note.path,
                            note.title,
                            spec.name,
                            f"Rating '{val}' outside 0..{spec.max_value}.",
                        )
                    )
                elif (
                    spec.widget == "progress"
                    and spec.mode == "value"
                    and not (0 <= float(val) <= spec.max_value)
                ):
                    issues.append(
                        ValidationIssue(
                            note.path,
                            note.title,
                            spec.name,
                            f"Progress value '{val}' outside 0..{spec.max_value}.",
                        )
                    )
            elif spec.widget == "link" and spec.source:
                src = spec.source.lower()
                if src not in link_cache:
                    link_cache[src] = {t.lower() for t in resolve_link_options(workspace, src)}
                if str(val).strip().lower() not in link_cache[src]:
                    issues.append(
                        ValidationIssue(
                            note.path,
                            note.title,
                            spec.name,
                            f"Broken {src} link: '{val}' does not match any {src} note.",
                        )
                    )
    return issues


HUD_SKIP_KEYS = {"type", "title", "name", "date", "created", "tags", "papyrus"}


def format_papyrus_hud_fields(
    schema: NoteSchema,
    meta: dict[str, Any],
    word_count: int = 0,
) -> str:
    """Format a compact, live-updating YAML widget summary line for the Papyrus Header Strip."""
    field_map = dict(schema.field_map())
    note_papyrus = meta.get("papyrus")
    # Also resolve any inline widget dicts defined in note frontmatter `papyrus.widgets:`,
    # checking canonical `papyrus.decks:` first and legacy `papyrus.windows:` as fallback.
    if isinstance(note_papyrus, dict):
        inline_widgets = note_papyrus.get("widgets")
        if not isinstance(inline_widgets, list):
            for list_key in ("decks", "windows"):
                raw_decks = note_papyrus.get(list_key)
                if isinstance(raw_decks, list):
                    first_deck = next((d for d in raw_decks if isinstance(d, dict)), None)
                    if isinstance(first_deck, dict):
                        inline_widgets = first_deck.get("widgets")
                        break
        if isinstance(inline_widgets, list):
            for item in inline_widgets:
                if not isinstance(item, dict):
                    continue
                fname = str(item.get("field") or item.get("name") or "").strip()
                wtype = str(item.get("type") or item.get("widget") or "").strip().lower()
                if not fname or wtype not in ALLOWED_WIDGET_TYPES:
                    continue
                field_map[fname] = parse_field_spec(fname, item)

    pinned: list[str] | None = None
    if isinstance(note_papyrus, dict) and isinstance(note_papyrus.get("pinned"), list):
        pinned = [str(k).strip() for k in note_papyrus["pinned"] if str(k).strip()]
    elif isinstance(schema.papyrus, dict) and isinstance(schema.papyrus.get("pinned"), list):
        pinned = [str(k).strip() for k in schema.papyrus["pinned"] if str(k).strip()]

    specs_to_show: list[FieldSpec] = []
    if pinned is not None:
        for key in pinned:
            specs_to_show.append(field_map.get(key, FieldSpec(name=key, widget="text")))
    else:
        seen: set[str] = set()
        for spec in schema.fields:
            val = meta.get(spec.name)
            if val not in (None, "", []):
                specs_to_show.append(spec)
                seen.add(spec.name)
        for key, val in meta.items():
            k = str(key)
            if k in seen or k in HUD_SKIP_KEYS or val in (None, "", []):
                continue
            if isinstance(val, bool):
                w = "toggle"
            elif isinstance(val, list):
                w = "list"
            elif isinstance(val, (int, float)):
                w = "number"
            else:
                w = "text"
            specs_to_show.append(FieldSpec(name=k, widget=w))
            seen.add(k)

    chips: list[str] = []
    for spec in specs_to_show:
        val = meta.get(spec.name)
        label = spec.display_label()
        if spec.widget == "progress":
            chips.append(f"{label} {format_widget_value(spec, val, word_count=word_count)}")
        elif spec.widget == "rating":
            chips.append(f"{label} {format_widget_value(spec, val)}")
        elif spec.widget == "toggle":
            mark = "[x]" if bool(val) else "[ ]"
            chips.append(f"{label} {mark}")
        elif spec.widget == "list":
            text = ", ".join(str(x) for x in val) if isinstance(val, list) else str(val or "")
            if text:
                chips.append(f"{label}: {text}")
        elif val not in (None, ""):
            unit = f" {spec.unit}" if (spec.widget == "number" and spec.unit and spec.unit != "%") else (
                "%" if (spec.widget == "number" and spec.unit == "%") else ""
            )
            chips.append(f"{label}: {val}{unit}")
        elif pinned is not None:
            chips.append(f"{label}: (unset)")

    if not chips:
        return "No YAML properties set yet — press Ctrl-K Y to configure."
    return "  ·  ".join(chips)
