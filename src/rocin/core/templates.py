"""Built-in Markdown templates, identifier validation, and custom Note Type scaffolding."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rocin.core.frontmatter import sanitize_tag
from rocin.core.icloud import exists_or_evicted
from rocin.core.io_utils import atomic_write_text, ensure_no_symlink_components

if TYPE_CHECKING:
    from rocin.core.workspace import Workspace

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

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
RESERVED_NON_NOTE_DIRS = frozenset({"templates", "schemas", "exports", "projects"})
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


def create_papyrus_type_files(
    workspace: Workspace,
    raw_name: str,
    fields: list[str] | None = None,
    scope: str = "project",
) -> tuple[Path, Path]:
    """Create both templates/<name>.md and schemas/<name>.yaml for a custom Note Type."""
    name, err = validate_template_name(raw_name)
    if err or name is None:
        raise ValueError(err or f"Invalid Papyrus type '{raw_name}'.")

    clean_scope = scope.strip().lower()
    use_project = workspace.is_project and clean_scope != "global"
    tpl_dir = workspace.templates_dir if use_project else workspace.global_templates_dir
    schema_dir = (workspace.base_dir / "schemas") if use_project else (workspace.root_dir / "schemas")
    target_root = workspace.base_dir if use_project else workspace.root_dir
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
