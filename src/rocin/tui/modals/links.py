"""Bidirectional WikiLinks and YAML Backlinks modal."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Label, ListItem, ListView, Static

from rocin.core import Note, Workspace, find_backlinks, find_outgoing_links
from rocin.tui.modals.base import _ThemedModal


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
