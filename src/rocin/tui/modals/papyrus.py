"""Papyrus Deck and visual Deck Builder modals."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.suggester import SuggestFromList
from textual.widgets import DataTable, Input, Label, ListItem, ListView, Static

from rocin.core import (
    PAPYRUS_ACTION_PRESETS,
    ActionOutcome,
    FieldSpec,
    LedgerResult,
    LedgerSyntaxError,
    Note,
    PapyrusDeckSpec,
    Workspace,
    build_papyrus_preset,
    cycle_widget_value,
    execute_papyrus_action,
    format_widget_value,
    parse_query,
    resolve_papyrus_deck,
    resolve_papyrus_decks,
    resolve_schema_for_note,
    run_ledger_query,
)
from rocin.tui.modals.base import PromptModal, _ThemedModal, _coerce_yaml_input


class PapyrusWindowBuilderModal(_ThemedModal):
    """Interactive YAML frontmatter Deck Builder for framing a note's Papyrus Deck."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    ROW_ACTIONS = ["open_reference", "open_main", "insert_link"]
    ACTION_PRESETS = ["keep", "research-hub", "scene-command", "revision-desk", "minimal"]

    def __init__(self, workspace: Workspace, note: Note, window_index: int = 0) -> None:
        super().__init__()
        self._ws = workspace
        self._note = note
        self._window_index = window_index
        decks = resolve_papyrus_decks(workspace, note)
        self._idx = max(0, min(window_index, len(decks) - 1))
        self._current_deck = decks[self._idx]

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
            yield Label(f"Deck Builder — {self._note.title}", classes="modal-title", markup=False)
            yield Static("Deck Title", classes="field-label", markup=False)
            yield Input(value=cur.title, placeholder="e.g. First Dawn Research Hub", id="pwb-title")
            yield Static("Widgets (comma-separated YAML keys)", classes="field-label", markup=False)
            yield Input(value=widget_csv, placeholder="e.g. status, pov, word_goal, tension", id="pwb-widgets")
            yield Static("Pinned on Header Strip (optional — comma-separated)", classes="field-label", markup=False)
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
            except LedgerSyntaxError as exc:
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
        if isinstance(existing_pap, dict) and (
            isinstance(existing_pap.get("decks"), list) or isinstance(existing_pap.get("windows"), list)
        ):
            list_key = "decks" if isinstance(existing_pap.get("decks"), list) else "windows"
            new_pap = dict(existing_pap)
            deck_list = list(existing_pap[list_key])
            if 0 <= self._idx < len(deck_list):
                deck_list[self._idx] = window_dict
            else:
                deck_list.append(window_dict)
            new_pap[list_key] = deck_list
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


# Canonical alias alongside legacy class name
DeckBuilderModal = PapyrusWindowBuilderModal


class PapyrusDeckModal(_ThemedModal):
    """YAML-framed Papyrus Deck combining live widgets, selectable Ledger tables, and safe actions."""

    BINDINGS = [
        ("escape", "save_and_close", "Close"),
    ]

    def __init__(self, workspace: Workspace, note: Note, window_index: int = 0) -> None:
        super().__init__()
        self._ws = workspace
        self._note = note
        self._windows: list[PapyrusDeckSpec] = resolve_papyrus_decks(workspace, note)
        self._window_idx = max(0, min(window_index, len(self._windows) - 1))
        self._meta: dict[str, Any] = dict(note.meta)
        self._changed = False
        self._any_persisted = False
        self._table_idx = 0
        self._table_result: LedgerResult | None = None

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
                "[Tab] Panel · [1-9] Action · [T] Table · [C] Customize Deck · [R] Ref Split · [S/Esc] Save",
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
            res = run_ledger_query(self._ws, spec.query, context_note=self._effective_note())
        except LedgerSyntaxError as exc:
            self._table_result = None
            self.query_one("#deck-status", Static).update(f"Table query error: {exc}")
            return
        self._table_result = res
        for col_idx, col in enumerate(res.columns):
            table.add_column(Text(col.label), key=f"{col_idx}:{col.field}")
        for idx, row in enumerate(res.rows):
            table.add_row(*(Text(v) for v in row.values), key=str(idx))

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
