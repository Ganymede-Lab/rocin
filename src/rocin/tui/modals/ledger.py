"""Interactive Ledger TABLE/LIST query dashboard modal."""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import DataTable, Input, Label, Static

from rocin.core import (
    PRESET_QUERIES,
    LedgerBlock,
    LedgerResult,
    LedgerSyntaxError,
    Note,
    Workspace,
    run_ledger_query,
)
from rocin.core.extensibility import discover_query_presets
from rocin.core.ledger import _infer_query_label
from rocin.tui.modals.base import PromptModal, _ThemedModal, _coerce_yaml_input


class LedgerModal(_ThemedModal):
    """Interactive Ledger TABLE/LIST dashboard with presets, row jump, and inline YAML edit."""

    BINDINGS = [
        ("escape", "cancel", "Close"),
    ]

    def __init__(
        self,
        workspace: Workspace,
        context_note: Note | None = None,
        note_queries: list[str] | None = None,
        note_blocks: list[LedgerBlock] | None = None,
    ) -> None:
        super().__init__()
        self._ws = workspace
        self._context_note = context_note
        if note_blocks is not None:
            self._note_blocks = list(note_blocks)
        elif note_queries:
            self._note_blocks = [
                LedgerBlock(title=_infer_query_label(q, idx), query=q)
                for idx, q in enumerate(note_queries, start=1)
            ]
        else:
            self._note_blocks = []
        self._note_query_index = 0
        self._active_source: str = "note" if self._note_blocks else "preset"
        merged = discover_query_presets(
            workspace, [(name, query) for _, name, query in PRESET_QUERIES]
        )
        self._presets: list[tuple[str, str, str]] = [
            (str(idx + 1) if idx < 9 else "", label, query)
            for idx, (label, query) in enumerate(merged)
        ]
        self._active_preset_name: str = self._presets[0][1]
        self._initial_query = (
            self._note_blocks[0].query if self._note_blocks else self._presets[0][2]
        )
        self._result: LedgerResult | None = None
        self._edited_paths: set[Path] = set()

    def _note_blocks_line(self) -> str:
        if not self._note_blocks:
            return ""
        note_name = self._context_note.title if self._context_note else "Active Note"
        if len(self._note_blocks) == 1:
            marker = "▸ " if self._active_source == "note" else ""
            return f'From "{note_name}" ([0] In This Note):  {marker}{self._note_blocks[0].title}'
        items = []
        for idx, blk in enumerate(self._note_blocks):
            active = self._active_source == "note" and idx == self._note_query_index
            prefix = "▸ " if active else ""
            items.append(f"{prefix}{idx + 1}. {blk.title}")
        return f'From "{note_name}" ([0] In This Note · cycle):  {"   ".join(items)}'

    def _presets_line(self) -> str:
        preset_bits = [
            f"[{k}]{name}" if k else name for k, name, _ in self._presets[:9]
        ]
        heading = "Presets" if len(self._presets) > len(PRESET_QUERIES) else "Built-in Presets"
        return f"{heading}: {'  '.join(preset_bits)}   ([/] Edit query)"

    def compose(self) -> ComposeResult:
        query_label = (
            "Ledger Query (press / to edit · Enter to run)"
            if self._note_blocks
            else "Ledger Query (press / to edit · save in any note with ```ledger ... ```)"
        )
        with Vertical(classes="modal-wide"):
            yield Label(f"Ledger — {self._ws.name}", classes="modal-title", markup=False)
            if self._note_blocks:
                yield Static(self._note_blocks_line(), id="dv-note-blocks", markup=False)
            yield Static(self._presets_line(), id="dv-presets", markup=False)
            yield Static(query_label, classes="field-label", markup=False)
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
            result = run_ledger_query(self._ws, query_text, context_note=self._context_note)
        except LedgerSyntaxError as exc:
            self._result = None
            status.update(f"Query error: {exc}")
            return

        self._result = result
        for col_idx, col in enumerate(result.columns):
            table.add_column(Text(col.label), key=f"{col_idx}:{col.field}")
        for idx, row in enumerate(result.rows):
            table.add_row(*(Text(v) for v in row.values), key=str(idx))

        count = len(result.rows)
        noun = "note" if count == 1 else "notes"
        msg = f"{count} {noun} matched"
        if self._active_source == "note" and self._note_blocks:
            blk = self._note_blocks[self._note_query_index]
            note_name = self._context_note.title if self._context_note else "Active Note"
            if len(self._note_blocks) > 1:
                msg += (
                    f' · Showing "{blk.title}" saved in {note_name} '
                    f"({self._note_query_index + 1}/{len(self._note_blocks)} · press 0 for next)"
                )
            else:
                msg += f' · Showing "{blk.title}" saved in {note_name}'
        elif self._active_source == "preset":
            msg += f" · Built-in preset: {self._active_preset_name}"
        else:
            msg += " · Custom query"
        status.update(msg)
        if self._note_blocks:
            self.query_one("#dv-note-blocks", Static).update(self._note_blocks_line())
        self.query_one("#dv-presets", Static).update(self._presets_line())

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
            self._active_source = "custom"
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
        if key == "0" and self._note_blocks:
            if self._active_source == "note" and len(self._note_blocks) > 1:
                self._note_query_index = (self._note_query_index + 1) % len(self._note_blocks)
            self._active_source = "note"
            q = self._note_blocks[self._note_query_index].query
            inp.value = q
            self._run_query(q)
            event.prevent_default()
            event.stop()
            return
        for preset_key, preset_name, preset_query in self._presets:
            if preset_key and key == preset_key:
                self._active_source = "preset"
                self._active_preset_name = preset_name
                inp.value = preset_query
                self._run_query(preset_query)
                event.prevent_default()
                event.stop()
                return

    def action_cancel(self) -> None:
        self.dismiss({"action": "close", "edited": list(self._edited_paths)})


# Backward-compatible alias
DataviewModal = LedgerModal
