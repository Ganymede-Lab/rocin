"""Note creation, Note Type creation, Quick Open, and YAML Properties modals."""

from __future__ import annotations

import difflib
import shlex
from pathlib import Path
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.suggester import SuggestFromList
from textual.widgets import Input, Label, ListItem, ListView, Static

from rocin.core import (
    PAPYRUS_DECK_PRESET_HINTS,
    Note,
    Workspace,
    matches_where,
)
from rocin.core.frontmatter import parse_where_clauses
from rocin.core.papyrus import list_papyrus_presets
from rocin.tui.modals.base import _ThemedModal, _coerce_yaml_input


class NewPapyrusTypeModal(_ThemedModal):
    """Create a custom Note Type (template + matching YAML UI schema) in-app."""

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
            yield Label("Create Custom Note Type", classes="modal-title", markup=False)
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


# Canonical alias alongside legacy class name
CreateNoteTypeModal = NewPapyrusTypeModal


class NewNoteModal(_ThemedModal):
    """Create a note/scene with Note Type, tags, and optional custom YAML key=val fields."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("ctrl+n", "new_type", "New Note Type"),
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
        self._window_presets = list_papyrus_presets(workspace)
        self._suggested_window: str | None = None
        self._error_field: str | None = None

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
                "Note Type (→ autocomplete · ↑/↓ pick · Ctrl-N new)",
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
                "Papyrus Deck (→ autocomplete · ↑/↓ pick preset or custom)",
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

    def _set_error(self, message: str, field: str | None = None) -> None:
        self._error_field = field if message else None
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
        hint = PAPYRUS_DECK_PRESET_HINTS.get(exact or "", "")
        line = "Decks:  " + "  ".join(chips)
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
            if not new_name or self._ws is None:
                self.query_one("#nn-template", Input).focus()
                return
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
            if self._error_field == "title":
                self._set_error("")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        title = self.query_one("#nn-title", Input).value.strip()
        if not title:
            self._set_error("Please enter a title before creating.", field="title")
            self.query_one("#nn-title", Input).focus()
            return
        raw_template = self.query_one("#nn-template", Input).value.strip()
        matched_template, suggestion = self._resolve_template(raw_template)
        if matched_template is None:
            self._suggested_template = suggestion
            new_hint = " · Ctrl-N create custom type" if self._ws is not None else ""
            if suggestion:
                self._set_error(
                    f"Unknown Note Type '{raw_template}' — did you mean '{suggestion}'? "
                    f"(↑/↓ accept{new_hint})",
                    field="template",
                )
            else:
                self._set_error(
                    f"Note Type '{raw_template}' doesn't exist yet — "
                    f"press Ctrl-N to create it or ↑/↓ to pick an existing type.",
                    field="template",
                )
            self.query_one("#nn-template", Input).focus()
            return

        raw_window = self.query_one("#nn-window", Input).value.strip()
        matched_window, win_sugg = self._resolve_window_preset(raw_window)
        if matched_window is None:
            self._suggested_window = win_sugg
            if win_sugg:
                self._set_error(
                    f"Unknown Papyrus Deck '{raw_window}' — did you mean '{win_sugg}'? (↑/↓ accept)",
                    field="window",
                )
            else:
                self._set_error(
                    f"Unknown Papyrus Deck '{raw_window}'. Choose: {', '.join(self._window_presets)}.",
                    field="window",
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
                        extra_meta[k.strip()] = _coerce_yaml_input(v.strip())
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

