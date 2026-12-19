"""Declarative YAML-driven Papyrus Decks (widgets, selectable Ledger tables, and safe actions)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rocin.core.ledger import format_cell_value, get_note_field
from rocin.core.schemas import (
    ALLOWED_WIDGET_TYPES,
    FieldSpec,
    _safe_int,
    parse_field_spec,
    resolve_schema_for_note,
)
from rocin.core.snapshots import create_snapshot
from rocin.core.workspace import Note, Workspace

THIS_VAR_RE = re.compile(r"\{\{\s*this\.([a-zA-Z0-9_.-]+)\s*\}\}")

ALLOWED_ACTIONS = {
    "set_field",
    "cycle_field",
    "snapshot",
    "open_reference",
    "open_main",
    "insert_snippet",
    "insert_link",
    "run_query",
    "toggle_view",
    "batch",
}
ALLOWED_TABLE_ON_SELECT = {"open_main", "open_reference", "insert_link"}
ALLOWED_TOGGLE_MODES = {"zen", "binder", "reference", "frontmatter", "typewriter", "theme"}
MAX_BATCH_STEPS = 10

PAPYRUS_DECK_PRESET_NAMES = [
    "default",
    "scene-command",
    "revision-desk",
    "research-hub",
    "custom",
]

PAPYRUS_DECK_PRESET_HINTS = {
    "default": "Inherit type's schema/built-in deck (clean frontmatter)",
    "scene-command": "Embed Scene Deck (POV table, status/goal widgets, quick actions)",
    "revision-desk": "Embed Revision Deck (revision meter, unfinished scenes, mark final)",
    "research-hub": "Embed Research Hub (lore lookup -> Ref Split + [[Link]] inserter)",
    "custom": "Open Deck Builder right after creating the note",
}

# Compatibility aliases preserved for existing callers
PAPYRUS_WINDOW_PRESET_NAMES = PAPYRUS_DECK_PRESET_NAMES
PAPYRUS_WINDOW_PRESET_HINTS = PAPYRUS_DECK_PRESET_HINTS

PAPYRUS_ACTION_PRESETS: dict[str, list[dict[str, Any]]] = {
    "research-hub": [
        {
            "key": "1",
            "label": "Open POV in Ref",
            "action": "open_reference",
            "target": "{{this.pov}}",
        },
        {
            "key": "2",
            "label": "All Characters",
            "action": "run_query",
            "query": "TABLE title, role, status FROM character SORT title ASC",
        },
        {
            "key": "3",
            "label": "Insert Research Note",
            "action": "insert_snippet",
            "text": "\n> [Research Note]: ",
        },
        {
            "key": "4",
            "label": "Snapshot",
            "action": "snapshot",
            "label_tag": "research",
        },
    ],
    "scene-command": [
        {
            "key": "1",
            "label": "Open POV in Ref",
            "action": "open_reference",
            "target": "{{this.pov}}",
        },
        {
            "key": "2",
            "label": "Mark Revised + Snap",
            "action": "batch",
            "steps": [
                {"action": "set_field", "field": "status", "value": "revise"},
                {"action": "snapshot", "label": "marked-revised"},
            ],
        },
        {
            "key": "3",
            "label": "Insert Scene Break",
            "action": "insert_snippet",
            "text": "\n\n* * *\n\n",
        },
        {
            "key": "4",
            "label": "Toggle Zen",
            "action": "toggle_view",
            "mode": "zen",
        },
    ],
    "revision-desk": [
        {
            "key": "1",
            "label": "Next Pass",
            "action": "cycle_field",
            "field": "revision_passes",
            "delta": 1,
        },
        {
            "key": "2",
            "label": "Mark Final + Snap",
            "action": "batch",
            "steps": [
                {"action": "set_field", "field": "status", "value": "final"},
                {"action": "snapshot", "label": "final-pass"},
            ],
        },
        {
            "key": "3",
            "label": "Snapshot",
            "action": "snapshot",
            "label_tag": "revision",
        },
        {
            "key": "4",
            "label": "Toggle Raw YAML",
            "action": "toggle_view",
            "mode": "frontmatter",
        },
    ],
    "minimal": [
        {
            "key": "1",
            "label": "Snapshot",
            "action": "snapshot",
            "label_tag": "deck",
        },
        {
            "key": "2",
            "label": "Toggle Zen",
            "action": "toggle_view",
            "mode": "zen",
        },
    ],
}


def list_papyrus_presets(workspace: Workspace | None = None) -> list[str]:
    """Return built-in Papyrus Deck preset names plus custom presets from schemas/presets.yaml."""
    names = [p for p in PAPYRUS_WINDOW_PRESET_NAMES if p != "custom"]
    if workspace is not None:
        from rocin.core.extensibility import discover_papyrus_presets

        for custom_name in sorted(discover_papyrus_presets(workspace)):
            if custom_name not in names and custom_name not in ("default", "custom"):
                names.append(custom_name)
    names.append("custom")
    return names


def build_papyrus_preset(
    preset_name: str, kind: str = "scene", workspace: Workspace | None = None
) -> dict[str, Any] | None:
    """Return a clean frontmatter-ready `papyrus:` dict for a named window preset."""
    name = preset_name.strip().lower()
    if name in ("", "default", "custom"):
        return None

    if workspace is not None:
        from rocin.core.extensibility import discover_papyrus_presets

        custom_presets = discover_papyrus_presets(workspace)
        if name in custom_presets:
            return dict(custom_presets[name])

    if name == "research-hub":
        return {
            "title": "Research Hub",
            "pinned": ["status", "pov", "word_goal"],
            "widgets": ["status", "pov", "word_goal", "synopsis"],
            "tables": [
                {
                    "label": "World & Lore Index (Enter -> Ref Split)",
                    "query": 'TABLE title, kind, status FROM * WHERE kind != "scene" SORT title ASC LIMIT 20',
                    "on_select": "open_reference",
                },
                {
                    "label": "Insert [[Wiki Link]] into Papyrus",
                    "query": "TABLE title, kind, status FROM * SORT title ASC LIMIT 20",
                    "on_select": "insert_link",
                },
            ],
            "actions": [dict(a) for a in PAPYRUS_ACTION_PRESETS["research-hub"]],
        }

    if name == "revision-desk":
        return {
            "title": "Revision Desk",
            "pinned": ["status", "revision_passes", "word_goal", "canon"],
            "widgets": [
                "status",
                {
                    "field": "revision_passes",
                    "type": "progress",
                    "label": "Revision Passes",
                    "mode": "value",
                    "max": 3,
                    "step": 1,
                    "unit": "passes",
                },
                "word_goal",
                "canon",
            ],
            "tables": [
                {
                    "label": "Scenes Needing Revision",
                    "query": 'TABLE title, status, pov, word_count FROM draft WHERE status != "final" SORT mtime DESC LIMIT 15',
                    "on_select": "open_main",
                },
            ],
            "actions": [dict(a) for a in PAPYRUS_ACTION_PRESETS["revision-desk"]],
        }

    if name == "scene-command":
        return {
            "title": "Scene Command Deck",
            "pinned": ["status", "pov", "word_goal", "tension"],
            "widgets": ["status", "pov", "word_goal", "tension", "canon"],
            "tables": [
                {
                    "label": "POV Scenes",
                    "query": 'TABLE title, status, word_count FROM draft WHERE pov = "{{this.pov}}" SORT mtime DESC LIMIT 10',
                    "on_select": "open_main",
                },
                {
                    "label": "Characters (Enter -> Ref Split)",
                    "query": "TABLE title, role, status FROM character SORT title ASC LIMIT 15",
                    "on_select": "open_reference",
                },
            ],
            "actions": [dict(a) for a in PAPYRUS_ACTION_PRESETS["scene-command"]],
        }

    return None


@dataclass
class PapyrusTableSpec:
    label: str
    query: str
    on_select: str = "open_main"


@dataclass
class PapyrusActionSpec:
    key: str
    label: str
    action: str
    params: dict[str, Any] = field(default_factory=dict)
    steps: list[PapyrusActionSpec] = field(default_factory=list)


@dataclass
class PapyrusDeckSpec:
    title: str
    widgets: list[FieldSpec]
    tables: list[PapyrusTableSpec]
    actions: list[PapyrusActionSpec]
    source: str = "default"  # "note", "schema", "default"


@dataclass
class ActionOutcome:
    """Declarative UI effect returned by executing a safe Papyrus action."""

    message: str = ""
    meta_changed: bool = False
    open_main: Path | None = None
    open_reference: Path | None = None
    insert_text: str | None = None
    run_query: str | None = None
    toggle_modes: list[str] = field(default_factory=list)
    close_deck: bool = False
    customize_window: bool = False
    window_index: int = 0


def interpolate_this(text: str, note: Note, meta_override: dict[str, Any] | None = None) -> str:
    """Substitute {{this.<field>}} references from the active note safely."""
    if "{{this." not in text.replace(" ", ""):
        return text

    effective_note = note
    if meta_override is not None:
        effective_note = Note(
            kind=note.kind,
            path=note.path,
            rel_path=note.rel_path,
            title=note.title,
            tags=note.tags,
            meta=meta_override,
            body=note.body,
            content=note.content,
            mtime=note.mtime,
            word_count=note.word_count,
            evicted=note.evicted,
        )

    def repl(match: re.Match[str]) -> str:
        field_name = match.group(1)
        val = get_note_field(effective_note, field_name)
        return format_cell_value(field_name, val)

    return THIS_VAR_RE.sub(repl, text)


def _parse_widget_item(item: Any) -> FieldSpec | None:
    if not isinstance(item, dict):
        return None
    fname = str(item.get("field") or item.get("name") or "").strip()
    if not fname:
        return None
    return parse_field_spec(fname, item)


def _parse_table_item(item: Any) -> PapyrusTableSpec | None:
    if not isinstance(item, dict):
        return None
    query = str(item.get("query") or "").strip()
    if not query:
        return None
    label = str(item.get("label") or "Table").strip()
    on_select = str(item.get("on_select") or "open_main").strip().lower()
    if on_select not in ALLOWED_TABLE_ON_SELECT:
        on_select = "open_main"
    return PapyrusTableSpec(label=label, query=query, on_select=on_select)


def _parse_action_item(item: Any, allow_batch: bool = True) -> PapyrusActionSpec | None:
    if not isinstance(item, dict):
        return None
    action = str(item.get("action") or "").strip().lower()
    if action not in ALLOWED_ACTIONS:
        return None
    if action == "batch" and not allow_batch:
        return None

    key = str(item.get("key") or "").strip()[:1]
    label = str(item.get("label") or action.replace("_", " ").title()).strip()
    params = {
        k: v
        for k, v in item.items()
        if k not in ("key", "label", "action", "steps")
    }
    steps: list[PapyrusActionSpec] = []
    if action == "batch":
        raw_steps = item.get("steps")
        if not isinstance(raw_steps, list):
            return None
        for raw_step in raw_steps[:MAX_BATCH_STEPS]:
            parsed_step = _parse_action_item(raw_step, allow_batch=False)
            if parsed_step is not None:
                steps.append(parsed_step)
        if not steps:
            return None
    return PapyrusActionSpec(key=key, label=label, action=action, params=params, steps=steps)


def _default_deck_for_note(workspace: Workspace, note: Note) -> PapyrusDeckSpec:
    schema = resolve_schema_for_note(workspace, note)
    widgets = list(schema.fields)
    if note.kind in ("scene", "entry"):
        tables = [
            PapyrusTableSpec(
                label="Draft Scenes",
                query="TABLE title, status, pov, word_count FROM draft SORT mtime DESC LIMIT 10",
                on_select="open_main",
            ),
            PapyrusTableSpec(
                label="Characters (Enter → Ref Split)",
                query="TABLE title, role, status FROM character SORT title ASC LIMIT 10",
                on_select="open_reference",
            ),
        ]
        actions = [
            PapyrusActionSpec(
                key="1",
                label="Open POV in Ref Split",
                action="open_reference",
                params={"target": "{{this.pov}}"},
            ),
            PapyrusActionSpec(
                key="2",
                label="Mark Revised + Snapshot",
                action="batch",
                steps=[
                    PapyrusActionSpec(
                        key="",
                        label="Set status",
                        action="set_field",
                        params={"field": "status", "value": "revise"},
                    ),
                    PapyrusActionSpec(
                        key="",
                        label="Snapshot",
                        action="snapshot",
                        params={"label": "marked-revised"},
                    ),
                ],
            ),
            PapyrusActionSpec(
                key="3",
                label="Insert Scene Break",
                action="insert_snippet",
                params={"text": "\n\n* * *\n\n"},
            ),
            PapyrusActionSpec(
                key="4",
                label="Toggle Zen Mode",
                action="toggle_view",
                params={"mode": "zen"},
            ),
        ]
    else:
        tables = [
            PapyrusTableSpec(
                label=f"Scenes Mentioning {note.title}",
                query=f'TABLE title, status, pov, word_count FROM draft WHERE pov = "{{{{this.title}}}}" SORT mtime DESC',
                on_select="open_main",
            ),
            PapyrusTableSpec(
                label="All Draft Scenes",
                query="TABLE title, status, word_count FROM draft SORT mtime DESC LIMIT 10",
                on_select="open_main",
            ),
        ]
        actions = [
            PapyrusActionSpec(
                key="1",
                label="Snapshot Note",
                action="snapshot",
                params={"label": "deck-snap"},
            ),
            PapyrusActionSpec(
                key="2",
                label="Toggle Zen Mode",
                action="toggle_view",
                params={"mode": "zen"},
            ),
        ]

    return PapyrusDeckSpec(
        title=f"{schema.title.replace(' Properties', '')} Deck",
        widgets=widgets,
        tables=tables,
        actions=actions,
        source="default",
    )


def _parse_single_deck_dict(
    raw_cfg: dict[str, Any],
    base: PapyrusDeckSpec,
    schema_fields: dict[str, FieldSpec],
    source: str,
) -> PapyrusDeckSpec:
    title = str(raw_cfg.get("title") or base.title).strip()

    widgets: list[FieldSpec] = []
    tables: list[PapyrusTableSpec] = []
    if isinstance(raw_cfg.get("widgets"), list):
        for item in raw_cfg["widgets"]:
            if isinstance(item, str):
                fname = item.strip()
                if not fname:
                    continue
                if fname in schema_fields:
                    widgets.append(schema_fields[fname])
                else:
                    widgets.append(FieldSpec(name=fname, widget="text"))
            elif isinstance(item, dict) and str(item.get("type") or "").strip().lower() == "table":
                tbl = _parse_table_item(item)
                if tbl is not None:
                    tables.append(tbl)
            else:
                w = _parse_widget_item(item)
                if w is not None:
                    widgets.append(w)
    else:
        widgets = base.widgets

    if isinstance(raw_cfg.get("tables"), list):
        for item in raw_cfg["tables"]:
            tbl = _parse_table_item(item)
            if tbl is not None:
                tables.append(tbl)
    elif not tables:
        tables = base.tables

    actions: list[PapyrusActionSpec] = []
    if isinstance(raw_cfg.get("actions"), list):
        auto_num = 1
        for item in raw_cfg["actions"]:
            act = _parse_action_item(item, allow_batch=True)
            if act is not None:
                if not act.key and auto_num <= 9:
                    act.key = str(auto_num)
                auto_num += 1
                actions.append(act)
    else:
        actions = base.actions

    return PapyrusDeckSpec(
        title=title,
        widgets=widgets,
        tables=tables,
        actions=actions,
        source=source,
    )


def resolve_papyrus_decks(workspace: Workspace, note: Note) -> list[PapyrusDeckSpec]:
    """Resolve one or more PapyrusDeckSpecs from `papyrus.decks:` (legacy `papyrus.windows:`), schema, or defaults."""
    base = _default_deck_for_note(workspace, note)
    schema = resolve_schema_for_note(workspace, note)
    schema_fields = schema.field_map()

    raw_cfg: dict[str, Any] | None = None
    source = "default"
    if isinstance(note.meta.get("papyrus"), dict):
        raw_cfg = note.meta["papyrus"]
        source = "note"
    elif isinstance(schema.papyrus, dict):
        raw_cfg = schema.papyrus
        source = "schema"

    if raw_cfg is None:
        return [base]

    # Prefer canonical `papyrus.decks:` and fall back silently to legacy `papyrus.windows:`.
    for list_key in ("decks", "windows"):
        raw_list = raw_cfg.get(list_key)
        if isinstance(raw_list, list):
            parsed_decks = [
                _parse_single_deck_dict(entry, base, schema_fields, source)
                for entry in raw_list
                if isinstance(entry, dict)
            ]
            if parsed_decks:
                return parsed_decks

    return [_parse_single_deck_dict(raw_cfg, base, schema_fields, source)]


# Compatibility alias preserved for existing callers
resolve_papyrus_windows = resolve_papyrus_decks


def resolve_papyrus_deck(workspace: Workspace, note: Note) -> PapyrusDeckSpec:
    """Build the primary PapyrusDeckSpec from note frontmatter `papyrus:`, schema, or defaults."""
    return resolve_papyrus_decks(workspace, note)[0]


def _find_note_by_target(workspace: Workspace, target: str) -> Note | None:
    q = target.strip().lower()
    if not q:
        return None
    notes = sorted(workspace.iter_notes(), key=lambda n: n.mtime, reverse=True)
    for note in notes:
        if note.title.lower() == q or note.path.name.lower() == q:
            return note
    for note in notes:
        if q in note.title.lower() or q in note.path.name.lower():
            return note
    return None


def execute_papyrus_action(
    workspace: Workspace,
    note: Note,
    meta: dict[str, Any],
    action_spec: PapyrusActionSpec,
    widget_specs: list[FieldSpec] | None = None,
) -> ActionOutcome:
    """Safely execute a single declarative Papyrus action (or bounded batch)."""
    outcome = ActionOutcome()
    act = action_spec.action
    params = action_spec.params

    if act not in ALLOWED_ACTIONS:
        outcome.message = f"Blocked disallowed action '{act}'."
        return outcome

    if act == "batch":
        messages: list[str] = []
        pending_updates: dict[str, Any] = {}
        for step in action_spec.steps[:MAX_BATCH_STEPS]:
            # Flush pending YAML edits to disk before taking a snapshot so snapshot reflects them
            if step.action == "snapshot" and pending_updates:
                workspace.update_note_fields(note.path, pending_updates)
                pending_updates.clear()
            before_meta = dict(meta)
            sub = execute_papyrus_action(workspace, note, meta, step, widget_specs=widget_specs)
            if sub.meta_changed:
                for k, v in meta.items():
                    if before_meta.get(k) != v:
                        pending_updates[k] = v
            if sub.message:
                messages.append(sub.message)
            outcome.meta_changed = outcome.meta_changed or sub.meta_changed
            if sub.open_main is not None:
                outcome.open_main = sub.open_main
            if sub.open_reference is not None:
                outcome.open_reference = sub.open_reference
            if sub.insert_text is not None:
                outcome.insert_text = (outcome.insert_text or "") + sub.insert_text
            if sub.run_query is not None:
                outcome.run_query = sub.run_query
            outcome.toggle_modes.extend(sub.toggle_modes)
            outcome.close_deck = outcome.close_deck or sub.close_deck
        if pending_updates:
            workspace.update_note_fields(note.path, pending_updates)
        outcome.message = " · ".join(messages) or f"Ran '{action_spec.label}'."
        return outcome

    if act == "set_field":
        fname = str(params.get("field") or "").strip()
        if not fname:
            outcome.message = "set_field missing 'field'."
            return outcome
        val = params.get("value")
        if isinstance(val, str):
            val = interpolate_this(val, note, meta_override=meta)
        meta[fname] = val
        outcome.meta_changed = True
        outcome.message = f"Set {fname} = {val}"
        return outcome

    if act == "cycle_field":
        from rocin.core.schemas import cycle_widget_value

        fname = str(params.get("field") or "").strip()
        spec = next((s for s in (widget_specs or []) if s.name == fname), None)
        if spec is None:
            outcome.message = f"Field '{fname}' not found in deck widgets."
            return outcome
        delta = -1 if _safe_int(params.get("delta", 1), 1) < 0 else 1
        new_val = cycle_widget_value(spec, meta.get(fname), delta, workspace)
        meta[fname] = new_val
        outcome.meta_changed = True
        outcome.message = f"{fname} → {new_val}"
        return outcome

    if act == "snapshot":
        raw_label = str(
            params.get("snapshot_label")
            or params.get("label_tag")
            or params.get("label")
            or "papyrus"
        )
        label = interpolate_this(raw_label, note, meta_override=meta)
        snap = create_snapshot(workspace, note.path, label=label)
        outcome.message = f"Snapshot saved: {snap.path.name}"
        return outcome

    if act in ("open_reference", "open_main"):
        raw_target = str(params.get("target") or "")
        target = interpolate_this(raw_target, note, meta_override=meta)
        if not target.strip():
            outcome.message = f"No target set for '{action_spec.label}'."
            return outcome
        matched = _find_note_by_target(workspace, target)
        if matched is None:
            outcome.message = f"No note matching '{target}'."
            return outcome
        resolved = workspace.ensure_inside_workspace(matched.path, allow_global_templates=False)
        if act == "open_reference":
            outcome.open_reference = resolved
            outcome.message = f"Opened '{matched.title}' in Reference Split"
        else:
            outcome.open_main = resolved
            outcome.message = f"Opened '{matched.title}' in Papyrus"
        outcome.close_deck = True
        return outcome

    if act == "insert_snippet":
        raw_text = str(params.get("text") or "")
        outcome.insert_text = interpolate_this(raw_text, note, meta_override=meta)
        outcome.close_deck = True
        outcome.message = f"Inserted snippet ({action_spec.label})"
        return outcome

    if act == "insert_link":
        raw_target = str(params.get("target") or "")
        target = interpolate_this(raw_target, note, meta_override=meta)
        if target:
            outcome.insert_text = f"[[{target}]]"
            outcome.close_deck = True
            outcome.message = f"Inserted link [[{target}]]"
        return outcome

    if act == "run_query":
        raw_q = str(params.get("query") or "")
        q = interpolate_this(raw_q, note, meta_override=meta)
        if q:
            outcome.run_query = q
            outcome.close_deck = True
            outcome.message = f"Running query..."
        return outcome

    if act == "toggle_view":
        mode = str(params.get("mode") or "").strip().lower()
        if mode in ALLOWED_TOGGLE_MODES:
            outcome.toggle_modes.append(mode)
            outcome.close_deck = True
            outcome.message = f"Toggled {mode}"
        else:
            outcome.message = f"Unknown view mode '{mode}'."
        return outcome

    return outcome
