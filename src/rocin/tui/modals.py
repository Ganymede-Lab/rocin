"""Keyboard-driven modal dialogs for Rocin."""

from __future__ import annotations

import difflib
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.suggester import SuggestFromList
from textual.widgets import DataTable, Input, Label, ListItem, ListView, Static

from rocin.core import (
    PAPYRUS_ACTION_PRESETS,
    PAPYRUS_WINDOW_PRESET_HINTS,
    PAPYRUS_WINDOW_PRESET_NAMES,
    PRESET_QUERIES,
    ActionOutcome,
    DataviewResult,
    DataviewSyntaxError,
    FieldSpec,
    Note,
    PapyrusDeckSpec,
    Snapshot,
    Workspace,
    build_papyrus_preset,
    compile_manuscript,
    create_project,
    create_snapshot,
    cycle_widget_value,
    detect_compile_backends,
    diff_snapshot,
    execute_papyrus_action,
    find_backlinks,
    find_outgoing_links,
    format_widget_value,
    list_projects,
    list_snapshots,
    matches_where,
    parse_query,
    resolve_papyrus_deck,
    resolve_papyrus_windows,
    resolve_schema_for_note,
    restore_snapshot,
    run_dataview_query,
)
from rocin.core.frontmatter import parse_where_clauses


def friendly_display_path(path: Path) -> str:
    """Format macOS iCloud Drive paths cleanly as 'iCloud Drive/...' for Finder clarity."""
    text = str(path)
    marker = "/Library/Mobile Documents/com~apple~CloudDocs/"
    if marker in text:
        return "iCloud Drive/" + text.split(marker, 1)[1]
    return text


def open_exported_file(workspace: Workspace, path: Path, reveal: bool = False) -> tuple[bool, str]:
    """Safely open or reveal an exported file inside workspace.exports_dir."""
    try:
        resolved = workspace.ensure_inside_workspace(path, allow_global_templates=False)
        exports_resolved = workspace.exports_dir.resolve()
        if exports_resolved not in resolved.parents:
            return False, "Refusing to open file outside exports/."
        if not resolved.exists():
            return False, f"File not found: {resolved.name}"
    except ValueError as exc:
        return False, str(exc)

    if sys.platform == "darwin":
        cmd = ["open", "-R", str(resolved)] if reveal else ["open", str(resolved)]
    elif sys.platform.startswith("linux"):
        target = resolved.parent if reveal else resolved
        cmd = ["xdg-open", str(target)]
    else:
        return False, f"Saved at {friendly_display_path(resolved)}"

    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return False, f"Could not launch viewer: {exc}"
    verb = "Revealed in Finder" if reveal else "Opened"
    return True, f"{verb}: {friendly_display_path(resolved)}"


class _ThemedModal(ModalScreen):
    """Base modal screen that inherits Rocin's active color theme class."""

    def _apply_active_theme(self) -> None:
        theme = getattr(self.app, "active_theme", "paper")
        self.add_class(f"theme-{theme}")


class PromptModal(_ThemedModal):
    """Simple keyboard-driven text prompt modal."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        title: str,
        placeholder: str = "",
        initial: str = "",
        hint: str = "Enter to confirm · Esc to cancel",
        field_label: str = "",
    ) -> None:
        super().__init__()
        self._title = title
        self._placeholder = placeholder
        self._initial = initial
        self._hint = hint
        self._field_label = field_label

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label(self._title, classes="modal-title", markup=False)
            if self._field_label:
                yield Static(self._field_label, classes="field-label", markup=False)
            yield Input(value=self._initial, placeholder=self._placeholder, id="prompt-input")
            yield Static(self._hint, classes="modal-hint", markup=False)

    def on_mount(self) -> None:
        self._apply_active_theme()
        self.query_one("#prompt-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())

    def action_cancel(self) -> None:
        self.dismiss(None)


class NewPapyrusTypeModal(_ThemedModal):
    """Create a custom Papyrus type (template + matching YAML UI schema) in-app."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, workspace: Workspace, initial_name: str = "") -> None:
        super().__init__()
        self._ws = workspace
        self._initial_name = initial_name.strip().lower()
        self._scopes: list[str] = ["project", "global"] if workspace.is_project else ["global"]

    def compose(self) -> ComposeResult:
        default_scope = self._scopes[0]
        scope_hint = "project | global  (↑/↓ toggle)" if len(self._scopes) > 1 else "global (active workspace)"
        with Vertical(classes="modal-box"):
            yield Label("Create Custom Papyrus Type", classes="modal-title", markup=False)
            yield Static("Type Name (required — letters, digits, hyphens)", classes="field-label", markup=False)
            yield Input(
                value=self._initial_name,
                placeholder="e.g. location, faction, lore, magic-system",
                id="npt-name",
            )
            yield Static("Starter YAML Fields (optional — comma-separated)", classes="field-label", markup=False)
            yield Input(
                placeholder="e.g. region, climate, faction",
                id="npt-fields",
            )
            yield Static(f"Scope — {scope_hint}", classes="field-label", markup=False)
            yield Input(
                value=default_scope,
                placeholder="project or global",
                id="npt-scope",
                suggester=SuggestFromList(self._scopes, case_sensitive=False),
            )
            yield Static("", id="npt-error", classes="modal-error hidden", markup=False)
            yield Static(
                "Tab next field · → accept autocomplete · ↑/↓ toggle scope · Enter create · Esc cancel",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        name_inp = self.query_one("#npt-name", Input)
        if self._initial_name:
            self.query_one("#npt-fields", Input).focus()
        else:
            name_inp.focus()

    def _set_error(self, msg: str) -> None:
        err = self.query_one("#npt-error", Static)
        err.update(msg)
        err.set_class(not bool(msg), "hidden")

    def on_key(self, event: events.Key) -> None:
        scope_inp = self.query_one("#npt-scope", Input)
        if scope_inp.has_focus and event.key in ("up", "down") and len(self._scopes) > 1:
            cur = scope_inp.value.strip().lower()
            idx = (self._scopes.index(cur) + 1) % len(self._scopes) if cur in self._scopes else 0
            chosen = self._scopes[idx]
            scope_inp.value = chosen
            scope_inp.cursor_position = len(chosen)
            self._set_error("")
            event.prevent_default()
            event.stop()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        raw_name = self.query_one("#npt-name", Input).value.strip()
        raw_fields = self.query_one("#npt-fields", Input).value.strip()
        raw_scope = self.query_one("#npt-scope", Input).value.strip().lower() or self._scopes[0]
        if raw_scope not in self._scopes:
            self._set_error(f"Scope must be {' or '.join(self._scopes)}.")
            self.query_one("#npt-scope", Input).focus()
            return
        fields = [part.strip() for part in raw_fields.split(",") if part.strip()] if raw_fields else []
        try:
            self._ws.create_papyrus_type(raw_name, fields=fields, scope=raw_scope)
        except (ValueError, FileExistsError) as exc:
            self._set_error(str(exc))
            self.query_one("#npt-name", Input).focus()
            return
        self.dismiss(raw_name.strip().lower())

    def action_cancel(self) -> None:
        self.dismiss(None)


class NewNoteModal(_ThemedModal):
    """Create a note/scene with template, tags, and optional custom YAML key=val fields."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("ctrl+n", "new_type", "New Papyrus Type"),
    ]

    def __init__(
        self,
        templates: list[str],
        default_template: str,
        workspace: Workspace | None = None,
        initial_title: str = "",
    ) -> None:
        super().__init__()
        self._ws = workspace
        self._templates = list(templates)
        self._default_template = default_template
        self._initial_title = initial_title.strip()
        self._suggested_template: str | None = None
        self._window_presets = list(PAPYRUS_WINDOW_PRESET_NAMES)
        self._suggested_window: str | None = None

    def compose(self) -> ComposeResult:
        tpl_list = ", ".join(self._templates)
        modal_heading = (
            f"Create Note for [[{self._initial_title}]]"
            if self._initial_title
            else "New Note / Scene"
        )
        with Vertical(classes="modal-box"):
            yield Label(modal_heading, classes="modal-title", markup=False)
            yield Static("Title (required)", classes="field-label", markup=False)
            yield Input(
                value=self._initial_title,
                placeholder="e.g. Don Quixote or The Windmills of Montiel",
                id="nn-title",
            )
            yield Static(
                "Papyrus Type (→ autocomplete · ↑/↓ pick · Ctrl-N new)",
                classes="field-label",
                markup=False,
            )
            yield Input(
                value=self._default_template,
                placeholder=f"Choose or type: {tpl_list}",
                id="nn-template",
                suggester=SuggestFromList(self._templates, case_sensitive=False),
            )
            yield Static("", id="nn-type-strip", classes="type-strip", markup=False)
            yield Static(
                "Papyrus Window (→ autocomplete · ↑/↓ pick preset or custom)",
                classes="field-label",
                markup=False,
            )
            yield Input(
                value="default",
                placeholder="default | scene-command | revision-desk | research-hub | custom",
                id="nn-window",
                suggester=SuggestFromList(self._window_presets, case_sensitive=False),
            )
            yield Static("", id="nn-window-strip", classes="type-strip", markup=False)
            yield Static("Tags (optional — space-separated)", classes="field-label", markup=False)
            yield Input(placeholder="e.g. :scene :act1 :draft", id="nn-tags")
            yield Static("Custom YAML Frontmatter (optional — key=value)", classes="field-label", markup=False)
            yield Input(
                placeholder='e.g. pov="Don Quixote" status=draft',
                id="nn-yaml",
            )
            yield Static("", id="nn-error", classes="modal-error hidden", markup=False)
            yield Static(
                "Tab next field · → autocomplete · ↑/↓ pick · Ctrl-N new type · Enter create · Esc cancel",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        self._refresh_type_strip(self._default_template)
        self._refresh_window_strip("default")
        if self._initial_title:
            tpl_inp = self.query_one("#nn-template", Input)
            tpl_inp.focus()
            tpl_inp.cursor_position = len(tpl_inp.value)
        else:
            self.query_one("#nn-title", Input).focus()

    def _set_error(self, message: str) -> None:
        err = self.query_one("#nn-error", Static)
        err.update(message)
        err.set_class(not bool(message), "hidden")

    def _refresh_type_strip(self, raw: str) -> None:
        strip = self.query_one("#nn-type-strip", Static)
        cleaned = raw.strip().lower()
        exact = next((t for t in self._templates if t.lower() == cleaned), None)
        if cleaned and exact is None:
            matches = [t for t in self._templates if cleaned in t.lower()]
            display_list = matches if matches else self._templates
        else:
            display_list = self._templates
        chips = [f"[{t}]" if exact and t == exact else t for t in display_list]
        suffix = "  |  Ctrl-N: + New type" if self._ws is not None else ""
        strip.update("Types:  " + "  ".join(chips) + suffix)

    def _refresh_window_strip(self, raw: str) -> None:
        strip = self.query_one("#nn-window-strip", Static)
        cleaned = raw.strip().lower() or "default"
        exact = next((p for p in self._window_presets if p == cleaned), None)
        chips = [f"[{p}]" if exact and p == exact else p for p in self._window_presets]
        hint = PAPYRUS_WINDOW_PRESET_HINTS.get(exact or "", "")
        line = "Windows:  " + "  ".join(chips)
        if hint:
            line += f"\n{hint}"
        strip.update(line)

    def _resolve_window_preset(self, raw: str) -> tuple[str | None, str | None]:
        cleaned = raw.strip().lower()
        if not cleaned:
            return "default", None
        if cleaned in self._window_presets:
            return cleaned, None
        prefix_hits = [p for p in self._window_presets if p.startswith(cleaned)]
        if prefix_hits:
            return None, prefix_hits[0]
        close = difflib.get_close_matches(cleaned, self._window_presets, n=1, cutoff=0.5)
        if close:
            return None, close[0]
        return None, None

    def _cycle_window_preset(self, delta: int) -> None:
        win_inp = self.query_one("#nn-window", Input)
        if self._suggested_window and self._suggested_window in self._window_presets:
            chosen = self._suggested_window
            self._suggested_window = None
        else:
            cur = win_inp.value.strip().lower()
            if cur in self._window_presets:
                idx = (self._window_presets.index(cur) + delta) % len(self._window_presets)
                chosen = self._window_presets[idx]
            else:
                chosen = self._window_presets[0] if delta >= 0 else self._window_presets[-1]
        win_inp.value = chosen
        win_inp.cursor_position = len(chosen)
        self._refresh_window_strip(chosen)
        self._set_error("")

    def _resolve_template(self, raw: str) -> tuple[str | None, str | None]:
        """Match raw template input against available templates or return a close suggestion."""
        cleaned = raw.strip()
        if not cleaned:
            return self._default_template, None
        lookup = {t.lower(): t for t in self._templates}
        low = cleaned.lower()
        if low in lookup:
            return lookup[low], None
        lowered_list = list(lookup.keys())
        prefix_hits = [lookup[k] for k in lowered_list if k.startswith(low)]
        if prefix_hits:
            return None, prefix_hits[0]
        close = difflib.get_close_matches(low, lowered_list, n=1, cutoff=0.5)
        if close:
            return None, lookup[close[0]]
        return None, None

    def _cycle_template(self, delta: int) -> None:
        if not self._templates:
            return
        tpl_inp = self.query_one("#nn-template", Input)
        if self._suggested_template and self._suggested_template in self._templates:
            chosen = self._suggested_template
            self._suggested_template = None
        else:
            cur = tpl_inp.value.strip().lower()
            lowered = [t.lower() for t in self._templates]
            if cur in lowered:
                idx = (lowered.index(cur) + delta) % len(self._templates)
            else:
                # Prefer cycling through prefix matches if user started typing
                prefix_matches = [t for t in self._templates if cur and t.lower().startswith(cur)]
                pool = prefix_matches if prefix_matches else self._templates
                chosen = pool[0] if delta >= 0 else pool[-1]
                tpl_inp.value = chosen
                tpl_inp.cursor_position = len(chosen)
                self._refresh_type_strip(chosen)
                self._set_error("")
                return
            chosen = self._templates[idx]
        tpl_inp.value = chosen
        tpl_inp.cursor_position = len(chosen)
        self._refresh_type_strip(chosen)
        self._set_error("")

    def action_new_type(self) -> None:
        if self._ws is None:
            return
        raw_tpl = self.query_one("#nn-template", Input).value.strip()
        matched, _ = self._resolve_template(raw_tpl)
        prefill = "" if matched is not None else raw_tpl

        def on_created(new_name: str | None) -> None:
            if not new_name:
                self.query_one("#nn-template", Input).focus()
                return
            assert self._ws is not None
            self._templates = sorted(self._ws.discover_templates().keys())
            tpl_inp = self.query_one("#nn-template", Input)
            tpl_inp.suggester = SuggestFromList(self._templates, case_sensitive=False)
            tpl_inp.value = new_name
            tpl_inp.cursor_position = len(new_name)
            self._suggested_template = None
            self._refresh_type_strip(new_name)
            self._set_error("")
            # Return focus to Title if empty, otherwise back to Papyrus Type
            if not self.query_one("#nn-title", Input).value.strip():
                self.query_one("#nn-title", Input).focus()
            else:
                tpl_inp.focus()

        self.app.push_screen(NewPapyrusTypeModal(self._ws, initial_name=prefill), on_created)

    def on_key(self, event: events.Key) -> None:
        tpl_inp = self.query_one("#nn-template", Input)
        if tpl_inp.has_focus and event.key in ("up", "down"):
            self._cycle_template(1 if event.key == "down" else -1)
            event.prevent_default()
            event.stop()
            return
        win_inp = self.query_one("#nn-window", Input)
        if win_inp.has_focus and event.key in ("up", "down"):
            self._cycle_window_preset(1 if event.key == "down" else -1)
            event.prevent_default()
            event.stop()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "nn-template":
            self._refresh_type_strip(event.value)
            matched, _ = self._resolve_template(event.value)
            if matched is not None:
                self._suggested_template = None
                self._set_error("")
        elif event.input.id == "nn-window":
            self._refresh_window_strip(event.value)
            matched, _ = self._resolve_window_preset(event.value)
            if matched is not None:
                self._suggested_window = None
                self._set_error("")
        elif event.input.id == "nn-title" and event.value.strip():
            err = self.query_one("#nn-error", Static)
            if "title" in str(err.render()).lower():
                self._set_error("")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        title = self.query_one("#nn-title", Input).value.strip()
        if not title:
            self._set_error("Please enter a title before creating.")
            self.query_one("#nn-title", Input).focus()
            return
        raw_template = self.query_one("#nn-template", Input).value.strip()
        matched_template, suggestion = self._resolve_template(raw_template)
        if matched_template is None:
            self._suggested_template = suggestion
            new_hint = " · Ctrl-N create custom type" if self._ws is not None else ""
            if suggestion:
                self._set_error(
                    f"Unknown Papyrus type '{raw_template}' — did you mean '{suggestion}'? "
                    f"(↑/↓ accept{new_hint})"
                )
            else:
                self._set_error(
                    f"Papyrus type '{raw_template}' doesn't exist yet — "
                    f"press Ctrl-N to create it or ↑/↓ to pick an existing type."
                )
            self.query_one("#nn-template", Input).focus()
            return

        raw_window = self.query_one("#nn-window", Input).value.strip()
        matched_window, win_sugg = self._resolve_window_preset(raw_window)
        if matched_window is None:
            self._suggested_window = win_sugg
            if win_sugg:
                self._set_error(
                    f"Unknown Papyrus window '{raw_window}' — did you mean '{win_sugg}'? (↑/↓ accept)"
                )
            else:
                self._set_error(
                    f"Unknown Papyrus window '{raw_window}'. Choose: {', '.join(self._window_presets)}."
                )
            self.query_one("#nn-window", Input).focus()
            return

        tags = self.query_one("#nn-tags", Input).value.strip().split()
        raw_yaml = self.query_one("#nn-yaml", Input).value.strip()
        extra_meta: dict[str, Any] = {}
        if raw_yaml:
            try:
                tokens = shlex.split(raw_yaml)
            except ValueError:
                tokens = raw_yaml.split()
            for token in tokens:
                if "=" in token:
                    k, v = token.split("=", 1)
                    if k.strip():
                        extra_meta[k.strip()] = v.strip()
        self.dismiss(
            {
                "title": title,
                "template": matched_template,
                "papyrus_window": matched_window,
                "tags": tags,
                "extra_meta": extra_meta,
            }
        )

    def action_cancel(self) -> None:
        self.dismiss(None)


class QuickOpenModal(_ThemedModal):
    """Fuzzy search + extensible YAML key=val filter modal for jumping to any note."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, notes: list[Note], title: str = "Quick Open / Search") -> None:
        super().__init__()
        self._all_notes = sorted(notes, key=lambda n: n.mtime, reverse=True)
        self._filtered: list[Note] = list(self._all_notes)
        self._title = title

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label(self._title, classes="modal-title", markup=False)
            yield Static("Filter (title, :tag, body text, or YAML key=value)", classes="field-label", markup=False)
            yield Input(
                placeholder="e.g. windmills  or  :part1  or  pov=Don Quixote",
                id="qo-input",
            )
            yield ListView(id="qo-list", classes="modal-list")
            yield Static("↑/↓ select · Enter open · Esc cancel", classes="modal-hint", markup=False)

    async def on_mount(self) -> None:
        self._apply_active_theme()
        await self._populate_list()
        self.query_one("#qo-input", Input).focus()

    async def _populate_list(self) -> None:
        lv = self.query_one("#qo-list", ListView)
        await lv.clear()
        for note in self._filtered[:60]:
            tags = " ".join(note.tags)
            cloud = " [iCloud]" if note.evicted else ""
            label = f"[{note.kind}] {note.title}{cloud}  {tags}  ({note.word_count}w)"
            await lv.append(ListItem(Label(label, markup=False)))
        if self._filtered:
            lv.index = 0

    def on_key(self, event: events.Key) -> None:
        inp = self.query_one("#qo-input", Input)
        if inp.has_focus and event.key in ("up", "down"):
            lv = self.query_one("#qo-list", ListView)
            if event.key == "down":
                lv.action_cursor_down()
            else:
                lv.action_cursor_up()
            event.prevent_default()
            event.stop()

    async def on_input_changed(self, event: Input.Changed) -> None:
        raw = event.value.strip()
        if not raw:
            self._filtered = list(self._all_notes)
            await self._populate_list()
            return

        where_tokens: list[str] = []
        text_tokens: list[str] = []
        try:
            split_tokens = shlex.split(raw)
        except ValueError:
            split_tokens = raw.split()
        for token in split_tokens:
            if "=" in token and not token.startswith("="):
                where_tokens.append(token)
            else:
                text_tokens.append(token.lower())

        try:
            where_filters = parse_where_clauses(where_tokens) if where_tokens else []
        except ValueError:
            where_filters = []

        results: list[Note] = []
        for note in self._all_notes:
            if where_filters and not matches_where(note.meta, where_filters):
                continue
            haystack = f"{note.title} {note.rel_path} {' '.join(note.tags)} {note.body}".lower()
            if all(tok in haystack for tok in text_tokens):
                results.append(note)
        self._filtered = results
        await self._populate_list()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if self._filtered:
            lv = self.query_one("#qo-list", ListView)
            idx = lv.index if lv.index is not None and 0 <= lv.index < len(self._filtered) else 0
            self.dismiss(self._filtered[idx].path)
        else:
            self.dismiss(None)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#qo-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._filtered):
            self.dismiss(self._filtered[lv.index].path)

    def action_cancel(self) -> None:
        self.dismiss(None)


class SnapshotModal(_ThemedModal):
    """Inspect, diff, create, or restore plain-file snapshots for the active note."""

    BINDINGS = [
        ("escape", "cancel", "Close"),
        ("r", "restore", "Restore Selected"),
        ("n", "new_snap", "Take Snapshot"),
    ]

    def __init__(self, workspace: Workspace, note_path: Path) -> None:
        super().__init__()
        self._ws = workspace
        self._note_path = note_path
        self._snapshots: list[Snapshot] = []

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label(f"Snapshots — {self._note_path.name}", classes="modal-title", markup=False)
            yield ListView(id="snap-list", classes="modal-list")
            yield Static("Select a snapshot to view diff.", id="snap-diff", classes="diff-view", markup=False)
            yield Static(
                "[N] Take snapshot now · [R] Restore selected (auto-backups current) · [Esc] Close",
                classes="modal-hint",
                markup=False,
            )

    async def on_mount(self) -> None:
        self._apply_active_theme()
        await self._reload()

    async def _reload(self) -> None:
        self._snapshots = list_snapshots(self._ws, self._note_path)
        lv = self.query_one("#snap-list", ListView)
        await lv.clear()
        if not self._snapshots:
            self.query_one("#snap-diff", Static).update("No snapshots yet. Press [N] to take one.")
            return
        for snap in self._snapshots:
            await lv.append(ListItem(Label(f"{snap.display_name}  ({snap.size} B)", markup=False)))
        lv.index = 0
        self._show_diff(0)
        lv.focus()

    def _show_diff(self, index: int) -> None:
        if 0 <= index < len(self._snapshots):
            diff_text = diff_snapshot(self._snapshots[index], self._note_path)
            if not diff_text.strip():
                diff_text = "(Identical to current draft)"
            self.query_one("#snap-diff", Static).update(diff_text)

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        lv = self.query_one("#snap-list", ListView)
        if lv.index is not None:
            self._show_diff(lv.index)

    async def action_new_snap(self) -> None:
        snap = create_snapshot(self._ws, self._note_path, label="manual")
        await self._reload()
        self.query_one("#snap-diff", Static).update(f"Created snapshot: {snap.path.name}")

    def action_restore(self) -> None:
        lv = self.query_one("#snap-list", ListView)
        if lv.index is None or not (0 <= lv.index < len(self._snapshots)):
            return
        snap = self._snapshots[lv.index]
        backup = restore_snapshot(self._ws, snap, self._note_path)
        self.dismiss(f"Restored {snap.path.name} (backup saved as {backup.path.name})")

    def action_cancel(self) -> None:
        self.dismiss(None)


class CompileModal(_ThemedModal):
    """Compile ordered Draft Binder to Markdown, SMF HTML, or Pandoc/Typst outputs."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, workspace: Workspace) -> None:
        super().__init__()
        self._ws = workspace
        backends = detect_compile_backends()
        self._formats: list[str] = ["markdown", "html"]
        if backends["typst"] or backends["pandoc"]:
            self._formats.append("pdf")
        if backends["pandoc"]:
            self._formats.extend(["docx", "epub"])
        self._backends = backends
        self._compiled_path: Path | None = None
        self._compiled_fmt: str = ""

    def compose(self) -> ComposeResult:
        extra = []
        if self._backends["typst"]:
            extra.append("pdf (typst)")
        if self._backends["pandoc"]:
            extra.append("docx/epub/pdf (pandoc)")
        avail = "markdown, html" + (
            f", {', '.join(extra)}" if extra else " (install pandoc/typst for pdf/docx/epub)"
        )
        with Vertical(classes="modal-box"):
            yield Label(f"Compile Manuscript — {self._ws.name}", classes="modal-title", markup=False)
            yield Static("Output Format (→ autocomplete · ↑/↓ cycle)", classes="field-label", markup=False)
            yield Static(f"Available: {avail}", classes="type-strip", markup=False)
            yield Input(
                value="markdown",
                placeholder="markdown | html | pdf | docx | epub",
                id="cmp-fmt",
                suggester=SuggestFromList(self._formats, case_sensitive=False),
            )
            yield Static("Manuscript Title", classes="field-label", markup=False)
            yield Input(value=self._ws.name.replace("-", " ").title(), placeholder="Manuscript Title", id="cmp-title")
            yield Static("Author Name (optional)", classes="field-label", markup=False)
            yield Input(placeholder="Author Name", id="cmp-author")
            yield Static("", id="cmp-success", classes="type-strip hidden", markup=False)
            yield Static("", id="cmp-error", classes="modal-error hidden", markup=False)
            yield Static(
                "Tab next field · ↑/↓ cycle format · Enter compile · Esc cancel",
                id="cmp-hint",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        self.query_one("#cmp-fmt", Input).focus()

    def _dismiss_compiled(self, msg: str | None = None) -> None:
        assert self._compiled_path is not None
        display = friendly_display_path(self._compiled_path)
        self.dismiss(
            {
                "message": msg or f"Compiled ({self._compiled_fmt}) -> {display}  (click bar to open)",
                "path": self._compiled_path,
            }
        )

    def on_key(self, event: events.Key) -> None:
        if self._compiled_path is not None:
            key = event.key.lower()
            if key == "o":
                _, msg = open_exported_file(self._ws, self._compiled_path, reveal=False)
                self._dismiss_compiled(msg)
                event.prevent_default()
                event.stop()
                return
            if key == "r":
                _, msg = open_exported_file(self._ws, self._compiled_path, reveal=True)
                self._dismiss_compiled(msg)
                event.prevent_default()
                event.stop()
                return
            if key == "enter":
                self._dismiss_compiled()
                event.prevent_default()
                event.stop()
                return

        fmt_inp = self.query_one("#cmp-fmt", Input)
        if fmt_inp.has_focus and event.key in ("up", "down") and self._formats:
            cur = fmt_inp.value.strip().lower()
            delta = 1 if event.key == "down" else -1
            idx = (self._formats.index(cur) + delta) % len(self._formats) if cur in self._formats else 0
            chosen = self._formats[idx]
            fmt_inp.value = chosen
            fmt_inp.cursor_position = len(chosen)
            err = self.query_one("#cmp-error", Static)
            err.update("")
            err.add_class("hidden")
            event.prevent_default()
            event.stop()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        fmt = self.query_one("#cmp-fmt", Input).value.strip() or "markdown"
        title = self.query_one("#cmp-title", Input).value.strip() or None
        author = self.query_one("#cmp-author", Input).value.strip()
        try:
            out = compile_manuscript(self._ws, fmt=fmt, title=title, author=author)
        except (ValueError, RuntimeError) as exc:
            err = self.query_one("#cmp-error", Static)
            err.update(f"Error: {exc}")
            err.remove_class("hidden")
            return
        self._compiled_path = out
        self._compiled_fmt = fmt
        err = self.query_one("#cmp-error", Static)
        err.update("")
        err.add_class("hidden")
        succ = self.query_one("#cmp-success", Static)
        succ.update(f"✓ Compiled ({fmt}) -> {friendly_display_path(out)}")
        succ.remove_class("hidden")
        self.query_one("#cmp-hint", Static).update(
            "[O] Open File · [R] Reveal in Finder · [Enter / Esc] Close"
        )
        self.set_focus(None)

    def action_cancel(self) -> None:
        if self._compiled_path is not None:
            self._dismiss_compiled()
        else:
            self.dismiss(None)


class ProjectModal(_ThemedModal):
    """Switch active Rocin project or create a new one."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, active_project: str | None) -> None:
        super().__init__()
        self._active = active_project
        self._choices: list[str] = ["global", *list_projects()]

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label("Projects — Switch or Create", classes="modal-title", markup=False)
            yield Static("Existing Projects (↑/↓ + Enter to switch)", classes="field-label", markup=False)
            yield ListView(id="proj-list", classes="modal-list")
            yield Static("Create New Project (lowercase letters, digits, hyphens)", classes="field-label", markup=False)
            yield Input(placeholder="e.g. winter-crown", id="proj-new")
            yield Static("", id="proj-error", classes="modal-error hidden", markup=False)
            yield Static(
                "↑/↓ + Enter select existing · Tab + type name + Enter create new · Esc cancel",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        lv = self.query_one("#proj-list", ListView)
        for idx, name in enumerate(self._choices):
            is_cur = (name == "global" and self._active is None) or (name == self._active)
            marker = "  (active)" if is_cur else ""
            lv.append(ListItem(Label(f"{name}{marker}", markup=False)))
            if is_cur:
                lv.index = idx
        lv.focus()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#proj-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._choices):
            self.dismiss(self._choices[lv.index])

    def on_input_submitted(self, event: Input.Submitted) -> None:
        raw = event.value.strip()
        if not raw:
            return
        try:
            ws = create_project(raw)
        except (ValueError, FileExistsError) as exc:
            err = self.query_one("#proj-error", Static)
            err.update(str(exc))
            err.remove_class("hidden")
            return
        self.dismiss(ws.project)

    def action_cancel(self) -> None:
        self.dismiss(None)


class MoveToFolderModal(_ThemedModal):
    """Choose a destination Binder folder (or Draft Root) for a Binder node."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, node_title: str, folders: list[tuple[str, str]]) -> None:
        super().__init__()
        self._node_title = node_title
        self._options: list[tuple[str | None, str]] = [(None, "(Draft Root)"), *folders]

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label(f"Move '{self._node_title}' to Folder", classes="modal-title", markup=False)
            yield ListView(id="move-list", classes="modal-list")
            yield Static(
                "↑/↓ select destination · Enter move · Esc cancel",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        lv = self.query_one("#move-list", ListView)
        for _, label in self._options:
            lv.append(ListItem(Label(label, markup=False)))
        lv.index = 0
        lv.focus()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#move-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._options):
            self.dismiss({"target_id": self._options[lv.index][0]})

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmModal(_ThemedModal):
    """Keyboard-only Y/N confirmation modal."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("n", "cancel", "No"),
        ("y", "confirm", "Yes"),
        ("enter", "confirm", "Confirm"),
    ]

    def __init__(self, title: str, message: str) -> None:
        super().__init__()
        self._title = title
        self._message = message

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label(self._title, classes="modal-title", markup=False)
            yield Static(self._message, markup=False)
            yield Static("[Y / Enter] Confirm · [N / Esc] Cancel", classes="modal-hint", markup=False)

    def on_mount(self) -> None:
        self._apply_active_theme()

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


def _coerce_yaml_input(raw: str) -> Any:
    low = raw.strip().lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", raw.strip()):
        return int(raw.strip())
    return raw


class DataviewModal(_ThemedModal):
    """Interactive Dataview TABLE/LIST dashboard with presets, row jump, and inline YAML edit."""

    BINDINGS = [
        ("escape", "cancel", "Close"),
    ]

    def __init__(
        self,
        workspace: Workspace,
        context_note: Note | None = None,
        note_queries: list[str] | None = None,
    ) -> None:
        super().__init__()
        self._ws = workspace
        self._context_note = context_note
        self._note_queries = note_queries or []
        self._initial_query = (
            self._note_queries[0] if self._note_queries else PRESET_QUERIES[0][2]
        )
        self._result: DataviewResult | None = None
        self._edited_paths: set[Path] = set()

    def compose(self) -> ComposeResult:
        preset_bits = [f"[{k}]{name}" for k, name, _ in PRESET_QUERIES]
        if self._note_queries:
            preset_bits.insert(0, "[0]Note Block")
        presets_line = "  ".join(preset_bits)
        with Vertical(classes="modal-wide"):
            yield Label(f"Ledger — {self._ws.name}", classes="modal-title", markup=False)
            yield Static(f"Presets: {presets_line}   ([/] Edit query)", id="dv-presets", markup=False)
            yield Static("Ledger Query (press / to edit · Enter to run)", classes="field-label", markup=False)
            yield Input(value=self._initial_query, placeholder="TABLE title, pov, status FROM draft WHERE ...", id="dv-query")
            yield Static("", id="dv-status", markup=False)
            yield DataTable(id="dv-table", classes="dv-table", cursor_type="row", zebra_stripes=True)
            yield Static(
                "[Enter] Open in Papyrus · [R] Open in Ref Split · [E] Edit YAML · [/] Edit Query · [Esc] Close",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        self._run_query(self._initial_query)
        self.query_one("#dv-table", DataTable).focus()

    def _run_query(self, query_text: str) -> None:
        table = self.query_one("#dv-table", DataTable)
        status = self.query_one("#dv-status", Static)
        table.clear(columns=True)
        try:
            result = run_dataview_query(self._ws, query_text, context_note=self._context_note)
        except DataviewSyntaxError as exc:
            self._result = None
            status.update(f"Query error: {exc}")
            return

        self._result = result
        for col in result.columns:
            table.add_column(col.label, key=col.field)
        for idx, row in enumerate(result.rows):
            table.add_row(*row.values, key=str(idx))

        count = len(result.rows)
        noun = "note" if count == 1 else "notes"
        status.update(f"{count} {noun} matched")

    def _selected_note(self) -> Note | None:
        if self._result is None or not self._result.rows:
            return None
        table = self.query_one("#dv-table", DataTable)
        row_idx = table.cursor_row
        if row_idx is None or not (0 <= row_idx < len(self._result.rows)):
            return None
        return self._result.rows[row_idx].note

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "dv-query":
            self._run_query(event.value.strip())
            self.query_one("#dv-table", DataTable).focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        note = self._selected_note()
        if note is not None:
            self.dismiss(
                {
                    "action": "open_main",
                    "path": note.path,
                    "edited": list(self._edited_paths),
                }
            )

    def _open_inline_yaml_edit(self) -> None:
        note = self._selected_note()
        if note is None:
            return

        def on_done(raw: str | None) -> None:
            if not raw:
                return
            try:
                tokens = shlex.split(raw)
            except ValueError:
                tokens = raw.split()
            updates: dict[str, Any] = {}
            for tok in tokens:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    if k.strip():
                        updates[k.strip()] = _coerce_yaml_input(v.strip())
            if not updates:
                self.query_one("#dv-status", Static).update("Use key=value format (e.g. status=revise)")
                return
            try:
                self._ws.update_note_fields(note.path, updates)
            except (ValueError, RuntimeError) as exc:
                self.query_one("#dv-status", Static).update(f"Edit failed: {exc}")
                return
            self._edited_paths.add(note.path.resolve())
            q = self.query_one("#dv-query", Input).value.strip()
            self._run_query(q)
            self.query_one("#dv-table", DataTable).focus()

        self.app.push_screen(
            PromptModal(
                f"Edit YAML — {note.title}",
                placeholder='e.g. status=revise pov="Don Quixote" act=1',
                field_label="YAML updates (key=value; empty value removes key)",
            ),
            on_done,
        )

    def on_key(self, event: events.Key) -> None:
        inp = self.query_one("#dv-query", Input)
        table = self.query_one("#dv-table", DataTable)

        if inp.has_focus:
            if event.key in ("down", "up"):
                table.focus()
                if event.key == "down":
                    table.action_cursor_down()
                else:
                    table.action_cursor_up()
                event.prevent_default()
                event.stop()
            return

        key = event.key.lower()
        if key == "slash" or event.character == "/":
            inp.focus()
            event.prevent_default()
            event.stop()
            return
        if key == "r":
            note = self._selected_note()
            if note is not None:
                self.dismiss(
                    {
                        "action": "open_reference",
                        "path": note.path,
                        "edited": list(self._edited_paths),
                    }
                )
            event.prevent_default()
            event.stop()
            return
        if key == "e":
            self._open_inline_yaml_edit()
            event.prevent_default()
            event.stop()
            return
        if key == "0" and self._note_queries:
            inp.value = self._note_queries[0]
            self._run_query(self._note_queries[0])
            event.prevent_default()
            event.stop()
            return
        for preset_key, _, preset_query in PRESET_QUERIES:
            if key == preset_key:
                inp.value = preset_query
                self._run_query(preset_query)
                event.prevent_default()
                event.stop()
                return

    def action_cancel(self) -> None:
        self.dismiss({"action": "close", "edited": list(self._edited_paths)})


class PropertiesModal(_ThemedModal):
    """Schema-driven interactive YAML UI widgets for the active note's frontmatter."""

    BINDINGS = [
        ("escape", "save_and_close", "Save & Close"),
    ]

    def __init__(self, workspace: Workspace, note: Note) -> None:
        super().__init__()
        self._ws = workspace
        self._note = note
        self._schema = resolve_schema_for_note(workspace, note)
        self._meta: dict[str, Any] = dict(note.meta)
        self._specs: list[FieldSpec] = []
        self._changed = False
        self._rebuild_specs()

    def _rebuild_specs(self) -> None:
        specs = list(self._schema.fields)
        known = {s.name for s in specs}
        reserved_display = {"papyrus"}
        for key, val in self._meta.items():
            if key in known or key in reserved_display:
                continue
            if isinstance(val, bool):
                widget = "toggle"
            elif isinstance(val, list):
                widget = "list"
            elif isinstance(val, (int, float)):
                widget = "number"
            else:
                widget = "text"
            specs.append(FieldSpec(name=str(key), widget=widget))
            known.add(str(key))
        self._specs = specs

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label(
                f"{self._schema.title} — {self._note.title} ({self._schema.origin})",
                classes="modal-title",
                markup=False,
            )
            yield ListView(id="prop-list", classes="modal-list")
            yield Static("", id="prop-detail", markup=False)
            yield Static(
                "↑/↓ field · ←/→/Space cycle · Enter edit · [A] Add key · [D] Clear · [S/Esc] Save & Close",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        self._render_rows(select_idx=0)
        self.query_one("#prop-list", ListView).focus()

    def _format_row(self, spec: FieldSpec, name_w: int) -> str:
        val = self._meta.get(spec.name)
        rendered = format_widget_value(spec, val, word_count=self._note.word_count)
        return f"{spec.display_label():{name_w}}  {rendered}"

    def _render_rows(self, select_idx: int | None = None) -> None:
        lv = self.query_one("#prop-list", ListView)
        cur_idx = select_idx if select_idx is not None else (lv.index or 0)
        if not self._specs:
            lv.clear()
            self.query_one("#prop-detail", Static).update("No fields yet. Press [A] to add a YAML key.")
            return
        name_w = max(12, max(len(s.display_label()) for s in self._specs))
        # Update existing rows in-place and append only newly added rows (avoids async lv.clear() highlight race)
        existing_count = len(lv.children)
        if existing_count <= len(self._specs):
            for idx in range(existing_count):
                lv.children[idx].query_one(Label).update(self._format_row(self._specs[idx], name_w))
            for idx in range(existing_count, len(self._specs)):
                lv.append(ListItem(Label(self._format_row(self._specs[idx], name_w), markup=False)))
        else:
            lv.clear()
            for spec in self._specs:
                lv.append(ListItem(Label(self._format_row(spec, name_w), markup=False)))
        clamped = max(0, min(cur_idx, len(self._specs) - 1))
        lv.index = clamped
        self._update_detail(clamped)

    def _update_detail(self, idx: int) -> None:
        if not (0 <= idx < len(self._specs)):
            return
        spec = self._specs[idx]
        hint = f"key: {spec.name} · widget: {spec.widget}"
        if spec.widget == "progress":
            if spec.mode == "value":
                hint += f" · mode: value (0..{spec.max_value}, step {spec.step})"
            else:
                hint += f" · mode: words (step {spec.step}w)"
        if spec.options:
            hint += f" · options: {' | '.join(spec.options)}"
        elif spec.source:
            hint += f" · linked to: {spec.source}"
        self.query_one("#prop-detail", Static).update(hint)

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        lv = self.query_one("#prop-list", ListView)
        if lv.index is not None:
            self._update_detail(lv.index)

    def _current_spec(self) -> tuple[int, FieldSpec] | None:
        lv = self.query_one("#prop-list", ListView)
        if lv.index is None or not (0 <= lv.index < len(self._specs)):
            return None
        return lv.index, self._specs[lv.index]

    def _step_current(self, delta: int) -> None:
        item = self._current_spec()
        if item is None:
            return
        idx, spec = item
        if spec.widget in ("text", "list"):
            self._edit_current()
            return
        new_val = cycle_widget_value(spec, self._meta.get(spec.name), delta, self._ws)
        self._meta[spec.name] = new_val
        self._changed = True
        self._render_rows(select_idx=idx)

    def _edit_current(self) -> None:
        item = self._current_spec()
        if item is None:
            return
        idx, spec = item
        cur_val = self._meta.get(spec.name)
        initial = ", ".join(str(x) for x in cur_val) if isinstance(cur_val, list) else ("" if cur_val is None else str(cur_val))

        def on_done(raw: str | None) -> None:
            if raw is None:
                return
            if raw == "":
                self._meta.pop(spec.name, None)
            elif spec.widget == "toggle":
                self._meta[spec.name] = raw.strip().lower() in ("true", "yes", "1", "on")
            elif spec.widget == "list":
                self._meta[spec.name] = [part.strip() for part in raw.split(",") if part.strip()]
            elif spec.widget in ("number", "progress", "rating"):
                try:
                    num = int(raw.strip())
                    if spec.widget == "rating":
                        num = max(0, min(spec.max_value, num))
                    elif spec.widget == "progress":
                        num = max(0, min(spec.max_value, num)) if spec.mode == "value" else max(0, num)
                    self._meta[spec.name] = num
                except ValueError:
                    self.query_one("#prop-detail", Static).update(f"Expected integer for {spec.name}.")
                    return
            else:
                self._meta[spec.name] = _coerce_yaml_input(raw)
            self._changed = True
            self._render_rows(select_idx=idx)
            self.query_one("#prop-list", ListView).focus()

        self.app.push_screen(
            PromptModal(
                f"Edit '{spec.display_label()}' ({spec.name})",
                initial=initial,
                field_label="Value (leave blank to clear)",
            ),
            on_done,
        )

    def _add_custom_field(self) -> None:
        def on_done(raw: str | None) -> None:
            if not raw or "=" not in raw:
                return
            k, v = raw.split("=", 1)
            k = k.strip()
            if not k:
                return
            self._meta[k] = _coerce_yaml_input(v.strip())
            self._changed = True
            self._rebuild_specs()
            self._render_rows(select_idx=len(self._specs) - 1)
            self.query_one("#prop-list", ListView).focus()

        self.app.push_screen(
            PromptModal(
                "Add Custom YAML Field",
                placeholder="e.g. weather=frost",
                field_label="Custom field (key=value)",
            ),
            on_done,
        )

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        self._edit_current()

    def on_key(self, event: events.Key) -> None:
        key = event.key.lower()
        if key in ("right", "space"):
            self._step_current(1)
            event.prevent_default()
            event.stop()
        elif key == "left":
            self._step_current(-1)
            event.prevent_default()
            event.stop()
        elif key == "e":
            self._edit_current()
            event.prevent_default()
            event.stop()
        elif key == "a":
            self._add_custom_field()
            event.prevent_default()
            event.stop()
        elif key in ("d", "backspace"):
            item = self._current_spec()
            if item is not None:
                idx, spec = item
                if spec.name in self._meta:
                    self._meta.pop(spec.name, None)
                    self._changed = True
                    self._render_rows(select_idx=idx)
            event.prevent_default()
            event.stop()
        elif key == "s":
            self.action_save_and_close()
            event.prevent_default()
            event.stop()

    def action_save_and_close(self) -> None:
        if not self._changed:
            self.dismiss(False)
            return
        # Compute full diff (including removed keys set to None)
        updates: dict[str, Any] = {}
        all_keys = set(self._note.meta.keys()) | set(self._meta.keys())
        for k in all_keys:
            if k not in self._meta:
                updates[k] = None
            elif self._note.meta.get(k) != self._meta[k]:
                updates[k] = self._meta[k]
        if updates:
            try:
                self._ws.update_note_fields(self._note.path, updates)
            except (ValueError, RuntimeError) as exc:
                self.query_one("#prop-detail", Static).update(f"Save error: {exc}")
                return
        self.dismiss(True)


class PapyrusWindowBuilderModal(_ThemedModal):
    """Interactive YAML frontmatter Pop-up Window Builder for framing a note's Papyrus Deck."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    ROW_ACTIONS = ["open_reference", "open_main", "insert_link"]
    ACTION_PRESETS = ["keep", "research-hub", "scene-command", "revision-desk", "minimal"]

    def __init__(self, workspace: Workspace, note: Note, window_index: int = 0) -> None:
        super().__init__()
        self._ws = workspace
        self._note = note
        self._window_index = window_index
        windows = resolve_papyrus_windows(workspace, note)
        self._idx = max(0, min(window_index, len(windows) - 1))
        self._current_deck = windows[self._idx]

    def compose(self) -> ComposeResult:
        cur = self._current_deck
        widget_csv = ", ".join(w.name for w in cur.widgets)
        raw_pap = self._note.meta.get("papyrus") if isinstance(self._note.meta.get("papyrus"), dict) else {}
        pinned_list = raw_pap.get("pinned") if isinstance(raw_pap.get("pinned"), list) else []
        pinned_csv = ", ".join(str(k) for k in pinned_list)
        tbl = cur.tables[0] if cur.tables else None
        tbl_label = tbl.label if tbl else "World & Lore Index"
        tbl_query = tbl.query if tbl else 'TABLE title, kind, status FROM * SORT title ASC LIMIT 20'
        tbl_action = tbl.on_select if tbl else "open_reference"

        with Vertical(classes="modal-box"):
            yield Label(f"Papyrus Window Builder — {self._note.title}", classes="modal-title", markup=False)
            yield Static("Window Title", classes="field-label", markup=False)
            yield Input(value=cur.title, placeholder="e.g. First Dawn Research Hub", id="pwb-title")
            yield Static("Widgets (comma-separated YAML keys)", classes="field-label", markup=False)
            yield Input(value=widget_csv, placeholder="e.g. status, pov, word_goal, tension", id="pwb-widgets")
            yield Static("Pinned on Papyrus Strip (optional — comma-separated)", classes="field-label", markup=False)
            yield Input(value=pinned_csv, placeholder="Leave blank for automatic", id="pwb-pinned")
            yield Static("Table Label (optional)", classes="field-label", markup=False)
            yield Input(value=tbl_label, placeholder="e.g. World & Lore Index", id="pwb-table-label")
            yield Static("Table Ledger Query (leave blank for no table)", classes="field-label", markup=False)
            yield Input(value=tbl_query, placeholder="TABLE title, kind, status FROM * SORT title ASC", id="pwb-table-query")
            yield Static("Table Row Action (→ autocomplete · ↑/↓ pick)", classes="field-label", markup=False)
            yield Input(
                value=tbl_action,
                placeholder="open_reference | open_main | insert_link",
                id="pwb-table-action",
                suggester=SuggestFromList(self.ROW_ACTIONS, case_sensitive=False),
            )
            yield Static("Quick Actions Preset (→ autocomplete · ↑/↓ pick)", classes="field-label", markup=False)
            yield Input(
                value="keep",
                placeholder="keep | research-hub | scene-command | revision-desk | minimal",
                id="pwb-actions",
                suggester=SuggestFromList(self.ACTION_PRESETS, case_sensitive=False),
            )
            yield Static("", id="pwb-error", classes="modal-error hidden", markup=False)
            yield Static(
                "Tab next field · → autocomplete · ↑/↓ pick · Enter save to YAML frontmatter · Esc cancel",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        self.query_one("#pwb-title", Input).focus()

    def _set_error(self, msg: str) -> None:
        err = self.query_one("#pwb-error", Static)
        err.update(msg)
        err.set_class(not bool(msg), "hidden")

    def _cycle_choice(self, inp_id: str, choices: list[str], delta: int) -> None:
        inp = self.query_one(inp_id, Input)
        cur = inp.value.strip().lower()
        idx = (choices.index(cur) + delta) % len(choices) if cur in choices else 0
        chosen = choices[idx]
        inp.value = chosen
        inp.cursor_position = len(chosen)
        self._set_error("")

    def on_key(self, event: events.Key) -> None:
        if event.key not in ("up", "down"):
            return
        delta = 1 if event.key == "down" else -1
        if self.query_one("#pwb-table-action", Input).has_focus:
            self._cycle_choice("#pwb-table-action", self.ROW_ACTIONS, delta)
            event.prevent_default()
            event.stop()
        elif self.query_one("#pwb-actions", Input).has_focus:
            self._cycle_choice("#pwb-actions", self.ACTION_PRESETS, delta)
            event.prevent_default()
            event.stop()

    def _serialize_existing_actions(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for act in self._current_deck.actions:
            entry: dict[str, Any] = {
                "key": act.key,
                "label": act.label,
                "action": act.action,
                **act.params,
            }
            if act.steps:
                entry["steps"] = [
                    {"action": s.action, **s.params} for s in act.steps
                ]
            out.append(entry)
        return out

    def on_input_submitted(self, event: Input.Submitted) -> None:
        title = self.query_one("#pwb-title", Input).value.strip() or f"{self._note.title} Deck"
        raw_widgets = self.query_one("#pwb-widgets", Input).value.strip()
        widgets = [part.strip() for part in raw_widgets.split(",") if part.strip()]
        raw_pinned = self.query_one("#pwb-pinned", Input).value.strip()
        pinned = [part.strip() for part in raw_pinned.split(",") if part.strip()]
        tbl_label = self.query_one("#pwb-table-label", Input).value.strip() or "Table"
        tbl_query = self.query_one("#pwb-table-query", Input).value.strip()
        tbl_action = self.query_one("#pwb-table-action", Input).value.strip().lower() or "open_reference"
        action_preset = self.query_one("#pwb-actions", Input).value.strip().lower() or "keep"

        if tbl_action not in self.ROW_ACTIONS:
            self._set_error(f"Table Row Action must be one of: {', '.join(self.ROW_ACTIONS)}.")
            self.query_one("#pwb-table-action", Input).focus()
            return
        if action_preset not in self.ACTION_PRESETS:
            self._set_error(f"Quick Actions Preset must be one of: {', '.join(self.ACTION_PRESETS)}.")
            self.query_one("#pwb-actions", Input).focus()
            return
        if tbl_query:
            try:
                parse_query(tbl_query)
            except DataviewSyntaxError as exc:
                self._set_error(f"Ledger query error: {exc}")
                self.query_one("#pwb-table-query", Input).focus()
                return

        tables: list[dict[str, Any]] = []
        if tbl_query:
            tables.append(
                {
                    "label": tbl_label,
                    "query": tbl_query,
                    "on_select": tbl_action,
                }
            )
            # Preserve any additional tables beyond table 0 when editing an existing multi-table deck
            for extra_tbl in self._current_deck.tables[1:]:
                tables.append(
                    {
                        "label": extra_tbl.label,
                        "query": extra_tbl.query,
                        "on_select": extra_tbl.on_select,
                    }
                )

        if action_preset == "keep":
            actions = self._serialize_existing_actions()
        else:
            actions = [dict(a) for a in PAPYRUS_ACTION_PRESETS[action_preset]]

        window_dict: dict[str, Any] = {
            "title": title,
            "widgets": widgets,
            "tables": tables,
            "actions": actions,
        }
        if pinned:
            window_dict["pinned"] = pinned

        existing_pap = self._note.meta.get("papyrus")
        if isinstance(existing_pap, dict) and isinstance(existing_pap.get("windows"), list):
            new_pap = dict(existing_pap)
            win_list = list(existing_pap["windows"])
            if 0 <= self._idx < len(win_list):
                win_list[self._idx] = window_dict
            else:
                win_list.append(window_dict)
            new_pap["windows"] = win_list
            if pinned:
                new_pap["pinned"] = pinned
        else:
            new_pap = window_dict

        try:
            self._ws.update_note_fields(self._note.path, {"papyrus": new_pap})
        except (ValueError, RuntimeError) as exc:
            self._set_error(f"Save error: {exc}")
            return
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


class PapyrusDeckModal(_ThemedModal):
    """YAML-framed Papyrus Pop-up Window combining live widgets, selectable tables, and safe actions."""

    BINDINGS = [
        ("escape", "save_and_close", "Close"),
    ]

    def __init__(self, workspace: Workspace, note: Note, window_index: int = 0) -> None:
        super().__init__()
        self._ws = workspace
        self._note = note
        self._windows: list[PapyrusDeckSpec] = resolve_papyrus_windows(workspace, note)
        self._window_idx = max(0, min(window_index, len(self._windows) - 1))
        self._meta: dict[str, Any] = dict(note.meta)
        self._changed = False
        self._any_persisted = False
        self._table_idx = 0
        self._table_result: DataviewResult | None = None

    @property
    def _deck(self) -> PapyrusDeckSpec:
        return self._windows[self._window_idx]

    def _title_line(self) -> str:
        win_tag = (
            f" [{self._window_idx + 1}/{len(self._windows)} · [/] switch]"
            if len(self._windows) > 1
            else ""
        )
        return f"PAPYRUS DECK — {self._deck.title}{win_tag} · {self._note.title} ({self._deck.source})"

    def _actions_line(self) -> str:
        action_str = "   ".join(
            f"[{a.key}] {a.label}" for a in self._deck.actions if a.key
        ) or "(No custom actions configured)"
        return f"ACTIONS:  {action_str}"

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-wide"):
            yield Label(self._title_line(), id="deck-title", classes="modal-title", markup=False)
            yield Static(
                "PROPERTIES  (↑/↓ field · ←/→/Space cycle · Enter edit)",
                id="deck-widgets-label",
                classes="deck-section-label",
                markup=False,
            )
            yield ListView(id="deck-widgets", classes="deck-widgets")
            yield Static("", id="deck-table-label", classes="deck-section-label", markup=False)
            yield DataTable(id="deck-table", classes="deck-table", cursor_type="row", zebra_stripes=True)
            yield Static(self._actions_line(), id="deck-actions", classes="deck-actions", markup=False)
            yield Static("", id="deck-status", markup=False)
            yield Static(
                "[Tab] Panel · [1-9] Action · [T] Table · [C] Customize Window · [R] Ref Split · [S/Esc] Save",
                classes="modal-hint",
                markup=False,
            )

    def _sync_panel_visibility(self) -> None:
        has_w = bool(self._deck.widgets)
        has_t = bool(self._deck.tables)
        self.query_one("#deck-widgets-label").set_class(not has_w, "hidden")
        self.query_one("#deck-widgets").set_class(not has_w, "hidden")
        self.query_one("#deck-table-label").set_class(not has_t, "hidden")
        self.query_one("#deck-table").set_class(not has_t, "hidden")

    async def on_mount(self) -> None:
        self._apply_active_theme()
        await self._refresh_window_view()

    async def _refresh_window_view(self) -> None:
        self.query_one("#deck-title", Label).update(self._title_line())
        self.query_one("#deck-actions", Static).update(self._actions_line())
        self._sync_panel_visibility()
        if self._deck.widgets:
            lv = self.query_one("#deck-widgets", ListView)
            await lv.clear()
            w = max(12, max(len(s.display_label()) for s in self._deck.widgets))
            for spec in self._deck.widgets:
                rendered = format_widget_value(spec, self._meta.get(spec.name), word_count=self._note.word_count)
                await lv.append(ListItem(Label(f"{spec.display_label():{w}}  {rendered}", markup=False)))
            lv.index = 0
        if self._deck.tables:
            self._table_idx = 0
            self._render_table()
        if self._deck.widgets:
            self.query_one("#deck-widgets", ListView).focus()
        elif self._deck.tables:
            self.query_one("#deck-table", DataTable).focus()

    def _effective_note(self) -> Note:
        return Note(
            kind=self._note.kind,
            path=self._note.path,
            rel_path=self._note.rel_path,
            title=self._note.title,
            tags=self._note.tags,
            meta=self._meta,
            body=self._note.body,
            content=self._note.content,
            mtime=self._note.mtime,
            word_count=self._note.word_count,
            evicted=self._note.evicted,
        )

    def _render_widgets(self, select_idx: int | None = None) -> None:
        if not self._deck.widgets:
            return
        lv = self.query_one("#deck-widgets", ListView)
        cur = select_idx if select_idx is not None else (lv.index or 0)
        w = max(12, max(len(s.display_label()) for s in self._deck.widgets))
        if len(lv.children) == len(self._deck.widgets):
            for idx, spec in enumerate(self._deck.widgets):
                rendered = format_widget_value(spec, self._meta.get(spec.name), word_count=self._note.word_count)
                lv.children[idx].query_one(Label).update(f"{spec.display_label():{w}}  {rendered}")
        else:
            lv.clear()
            for spec in self._deck.widgets:
                rendered = format_widget_value(spec, self._meta.get(spec.name), word_count=self._note.word_count)
                lv.append(ListItem(Label(f"{spec.display_label():{w}}  {rendered}", markup=False)))
        lv.index = max(0, min(cur, len(self._deck.widgets) - 1))

    def _render_table(self) -> None:
        if not self._deck.tables:
            return
        spec = self._deck.tables[self._table_idx]
        idx_tag = f" ({self._table_idx + 1}/{len(self._deck.tables)} · [T] next)" if len(self._deck.tables) > 1 else ""
        self.query_one("#deck-table-label", Static).update(
            f"TABLE: {spec.label}{idx_tag}  [Enter → {spec.on_select}]"
        )
        table = self.query_one("#deck-table", DataTable)
        table.clear(columns=True)
        try:
            res = run_dataview_query(self._ws, spec.query, context_note=self._effective_note())
        except DataviewSyntaxError as exc:
            self._table_result = None
            self.query_one("#deck-status", Static).update(f"Table query error: {exc}")
            return
        self._table_result = res
        for col in res.columns:
            table.add_column(col.label, key=col.field)
        for idx, row in enumerate(res.rows):
            table.add_row(*row.values, key=str(idx))

    def _persist_meta_if_changed(self) -> bool:
        if not self._changed:
            return False
        updates: dict[str, Any] = {}
        all_keys = set(self._note.meta.keys()) | set(self._meta.keys())
        for k in all_keys:
            if k not in self._meta:
                updates[k] = None
            elif self._note.meta.get(k) != self._meta[k]:
                updates[k] = self._meta[k]
        if updates:
            try:
                self._ws.update_note_fields(self._note.path, updates)
            except (ValueError, RuntimeError) as exc:
                self.query_one("#deck-status", Static).update(f"Save error: {exc}")
                return False
            self._note = self._ws.load_note(self._note.path)
            self._meta = dict(self._note.meta)
            self._changed = False
            self._any_persisted = True
            return True
        return False

    def _step_widget(self, delta: int) -> None:
        if not self._deck.widgets:
            return
        lv = self.query_one("#deck-widgets", ListView)
        if lv.index is None or not (0 <= lv.index < len(self._deck.widgets)):
            return
        idx = lv.index
        spec = self._deck.widgets[idx]
        if spec.widget in ("text", "list"):
            self._edit_widget(idx)
            return
        self._meta[spec.name] = cycle_widget_value(spec, self._meta.get(spec.name), delta, self._ws)
        self._changed = True
        self._render_widgets(select_idx=idx)
        if self._deck.tables:
            self._render_table()

    def _edit_widget(self, idx: int) -> None:
        spec = self._deck.widgets[idx]
        cur_val = self._meta.get(spec.name)
        initial = ", ".join(str(x) for x in cur_val) if isinstance(cur_val, list) else ("" if cur_val is None else str(cur_val))

        def on_done(raw: str | None) -> None:
            if raw is None:
                return
            if raw == "":
                self._meta.pop(spec.name, None)
            elif spec.widget == "toggle":
                self._meta[spec.name] = raw.strip().lower() in ("true", "yes", "1", "on")
            elif spec.widget == "list":
                self._meta[spec.name] = [p.strip() for p in raw.split(",") if p.strip()]
            elif spec.widget in ("number", "progress", "rating"):
                try:
                    num = int(raw.strip())
                    if spec.widget == "rating":
                        num = max(0, min(spec.max_value, num))
                    elif spec.widget == "progress":
                        num = max(0, min(spec.max_value, num)) if spec.mode == "value" else max(0, num)
                    self._meta[spec.name] = num
                except ValueError:
                    self.query_one("#deck-status", Static).update(f"Expected integer for {spec.name}.")
                    return
            else:
                self._meta[spec.name] = _coerce_yaml_input(raw)
            self._changed = True
            self._render_widgets(select_idx=idx)
            if self._deck.tables:
                self._render_table()
            self.query_one("#deck-widgets", ListView).focus()

        self.app.push_screen(
            PromptModal(
                f"Edit '{spec.display_label()}' ({spec.name})",
                initial=initial,
                field_label="Value (leave blank to clear)",
            ),
            on_done,
        )

    def _selected_table_note(self) -> Note | None:
        if self._table_result is None or not self._table_result.rows:
            return None
        table = self.query_one("#deck-table", DataTable)
        row_idx = table.cursor_row
        if row_idx is None or not (0 <= row_idx < len(self._table_result.rows)):
            return None
        return self._table_result.rows[row_idx].note

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if self._deck.widgets:
            lv = self.query_one("#deck-widgets", ListView)
            if lv.index is not None and 0 <= lv.index < len(self._deck.widgets):
                self._edit_widget(lv.index)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        note = self._selected_table_note()
        if note is None or not self._deck.tables:
            return
        saved = self._persist_meta_if_changed()
        mode = self._deck.tables[self._table_idx].on_select
        outcome = ActionOutcome(meta_changed=saved or self._any_persisted, close_deck=True)
        if mode == "open_reference":
            outcome.open_reference = note.path
            outcome.message = f"Opened '{note.title}' in Reference Split"
        elif mode == "insert_link":
            outcome.insert_text = f"[[{note.title}]]"
            outcome.message = f"Inserted link [[{note.title}]]"
        else:
            outcome.open_main = note.path
            outcome.message = f"Opened '{note.title}' in Papyrus"
        self.dismiss(outcome)

    def _trigger_action_key(self, key: str) -> bool:
        match = next((a for a in self._deck.actions if a.key.lower() == key), None)
        if match is None:
            return False
        # Persist any in-flight widget edits before running snapshot/open actions
        saved_before = self._persist_meta_if_changed()
        outcome = execute_papyrus_action(
            self._ws,
            self._note,
            self._meta,
            match,
            widget_specs=self._deck.widgets,
        )
        if outcome.meta_changed:
            self._changed = True
            self._persist_meta_if_changed()
            self._any_persisted = True
            self._render_widgets()
            if self._deck.tables:
                self._render_table()
        outcome.meta_changed = outcome.meta_changed or saved_before or self._any_persisted
        if outcome.close_deck:
            self.dismiss(outcome)
            return True
        self.query_one("#deck-status", Static).update(outcome.message)
        return True

    async def on_key(self, event: events.Key) -> None:
        key = event.key.lower()

        # 1-9 declarative action hotkeys work from either panel
        if len(key) == 1 and key in "123456789" and self._trigger_action_key(key):
            event.prevent_default()
            event.stop()
            return

        if key == "c":
            saved = self._persist_meta_if_changed()
            self.dismiss(
                ActionOutcome(
                    meta_changed=saved or self._any_persisted,
                    customize_window=True,
                    window_index=self._window_idx,
                )
            )
            event.prevent_default()
            event.stop()
            return

        if len(self._windows) > 1 and (event.character in ("[", "]") or key in ("left_square_bracket", "right_square_bracket")):
            delta = -1 if (event.character == "[" or key == "left_square_bracket") else 1
            self._window_idx = (self._window_idx + delta) % len(self._windows)
            await self._refresh_window_view()
            event.prevent_default()
            event.stop()
            return

        if key == "t" and len(self._deck.tables) > 1:
            self._table_idx = (self._table_idx + 1) % len(self._deck.tables)
            self._render_table()
            event.prevent_default()
            event.stop()
            return

        if key == "s":
            self.action_save_and_close()
            event.prevent_default()
            event.stop()
            return

        # Panel-specific shortcuts
        if self._deck.widgets and self.query_one("#deck-widgets", ListView).has_focus:
            if key in ("right", "space"):
                self._step_widget(1)
                event.prevent_default()
                event.stop()
                return
            if key == "left":
                self._step_widget(-1)
                event.prevent_default()
                event.stop()
                return
            if key == "e":
                lv = self.query_one("#deck-widgets", ListView)
                if lv.index is not None:
                    self._edit_widget(lv.index)
                event.prevent_default()
                event.stop()
                return

        if self._deck.tables and self.query_one("#deck-table", DataTable).has_focus:
            if key == "r":
                note = self._selected_table_note()
                if note is not None:
                    saved = self._persist_meta_if_changed()
                    self.dismiss(
                        ActionOutcome(
                            meta_changed=saved or self._any_persisted,
                            open_reference=note.path,
                            message=f"Opened '{note.title}' in Reference Split",
                            close_deck=True,
                        )
                    )
                event.prevent_default()
                event.stop()
                return

    def action_save_and_close(self) -> None:
        saved = self._persist_meta_if_changed()
        changed = saved or self._any_persisted
        self.dismiss(ActionOutcome(meta_changed=changed, message="Papyrus Deck saved." if changed else ""))


class LinksModal(_ThemedModal):
    """Browse outgoing [[WikiLinks]] / YAML links and incoming backlinks for the active note."""

    BINDINGS = [("escape", "cancel", "Close")]

    def __init__(self, workspace: Workspace, note: Note) -> None:
        super().__init__()
        self._ws = workspace
        self._note = note
        all_notes = workspace.iter_notes()
        self._outgoing = find_outgoing_links(workspace, note, notes=all_notes)
        self._backlinks = find_backlinks(workspace, note, notes=all_notes)
        # Unified selectable rows: (display_label, detail_text, target_path_or_None, unresolved_title_or_None)
        self._rows: list[tuple[str, str, Path | None, str | None]] = []
        for wl in self._outgoing:
            if wl.resolved_note is not None:
                via_tag = f" ({wl.via})" if wl.via != "wikilink" else ""
                label = f"→ [{wl.resolved_note.kind}] {wl.resolved_note.title}{via_tag}"
                detail = f"Outgoing link → {wl.resolved_note.rel_path} · {wl.snippet}"
                self._rows.append((label, detail, wl.resolved_note.path, None))
            else:
                label = f"→ [[{wl.target}]]  (+ Enter create · R create in Ref)"
                detail = f"Unresolved link '{wl.target}' — press Enter to create in Papyrus or [R] in Ref Split. · {wl.snippet}"
                self._rows.append((label, detail, None, wl.target))
        for bl in self._backlinks:
            via_str = "[[link]]" if bl.via == "wikilink" else bl.via
            label = f"← [{bl.source_note.kind}] {bl.source_note.title}  (via {via_str})"
            detail = f"Backlink from {bl.source_note.rel_path} · {bl.snippet}"
            self._rows.append((label, detail, bl.source_note.path, None))

    def compose(self) -> ComposeResult:
        counts = f"{len(self._outgoing)} outgoing · {len(self._backlinks)} backlinks"
        with Vertical(classes="modal-box"):
            yield Label(f"Links & Backlinks — {self._note.title} ({counts})", classes="modal-title", markup=False)
            yield ListView(id="links-list", classes="modal-list")
            yield Static("", id="links-detail", markup=False)
            yield Static(
                "↑/↓ select · Enter open/create in Papyrus · [R] Open/create in Ref Split · Esc close",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        lv = self.query_one("#links-list", ListView)
        if not self._rows:
            self.query_one("#links-detail", Static).update(
                "No outgoing [[links]] or incoming backlinks yet. Tip: use [[Note Title]] in prose or a YAML link field."
            )
            return
        for label, _, _, _ in self._rows:
            lv.append(ListItem(Label(label, markup=False)))
        lv.index = 0
        self._update_detail(0)
        lv.focus()

    def _update_detail(self, idx: int) -> None:
        if 0 <= idx < len(self._rows):
            self.query_one("#links-detail", Static).update(self._rows[idx][1])

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        lv = self.query_one("#links-list", ListView)
        if lv.index is not None:
            self._update_detail(lv.index)

    def _open_selected(self, mode: str) -> None:
        lv = self.query_one("#links-list", ListView)
        if lv.index is None or not (0 <= lv.index < len(self._rows)):
            return
        _, detail, path, unresolved_title = self._rows[lv.index]
        if path is None:
            if unresolved_title:
                create_action = "create_reference" if mode == "open_reference" else "create_main"
                self.dismiss({"action": create_action, "title": unresolved_title})
            else:
                self.query_one("#links-detail", Static).update(detail)
            return
        self.dismiss({"action": mode, "path": path})

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        self._open_selected("open_main")

    def on_key(self, event: events.Key) -> None:
        if event.key.lower() == "r":
            self._open_selected("open_reference")
            event.prevent_default()
            event.stop()

    def action_cancel(self) -> None:
        self.dismiss(None)
