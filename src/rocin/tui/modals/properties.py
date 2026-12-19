"""Interactive YAML Properties modal driven by schemas/<kind>.yaml widgets."""

from __future__ import annotations

from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Label, ListItem, ListView, Static

from rocin.core import (
    FieldSpec,
    Note,
    Workspace,
    cycle_widget_value,
    format_widget_value,
    resolve_schema_for_note,
)
from rocin.tui.modals.base import PromptModal, _ThemedModal, _coerce_yaml_input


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
