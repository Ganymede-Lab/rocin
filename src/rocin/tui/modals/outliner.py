"""Scannable Draft Outliner / Corkboard modal (Ctrl-Q O) with status, POV, goals & reordering."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Label, ListItem, ListView, Static

from rocin.core.binder import Binder, BinderNode
from rocin.core.schemas import _safe_int
from rocin.core.workspace import Workspace
from rocin.tui.modals.base import _ThemedModal


@dataclass
class _OutlinerRow:
    node_id: str
    node_type: str  # "folder" | "file"
    title: str
    depth: int
    path: Path | None
    status: str
    pov: str
    words: int
    goal: int
    synopsis: str
    scene_count: int = 0


def _goal_bar(words: int, goal: int, width: int = 8) -> str:
    if goal <= 0:
        return f"{words:,}w"
    pct = min(100, int((words / goal) * 100))
    filled = round((pct / 100) * width)
    bar = "█" * filled + "░" * (width - filled)
    return f"[{bar}] {pct:3d}% ({words:,}/{goal:,}w)"


class OutlinerModal(_ThemedModal):
    """Scannable Draft Binder overview with status, POV, word goals, and keyboard reordering."""

    BINDINGS = [
        ("escape", "cancel", "Close"),
    ]

    def __init__(self, workspace: Workspace, binder: Binder) -> None:
        super().__init__()
        self._ws = workspace
        self._binder = binder
        self._rows: list[_OutlinerRow] = []
        self._reordered = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-wide"):
            yield Label(f"Outliner / Corkboard — {self._ws.name}", classes="modal-title", markup=False)
            yield Static("", id="outliner-summary", classes="type-strip", markup=False)
            yield ListView(id="outliner-list", classes="modal-list")
            yield Static("", id="outliner-detail", classes="modal-hint", markup=False)
            yield Static(
                "↑/↓ navigate · [U]/[J] Move Up/Down · [Enter] Open in Papyrus · [R] Open in Ref · [Esc] Close",
                classes="modal-hint",
                markup=False,
            )

    async def on_mount(self) -> None:
        self._apply_active_theme()
        await self._reload()

    def _collect_rows(self) -> tuple[list[_OutlinerRow], int, int, int]:
        rows: list[_OutlinerRow] = []
        total_words = 0
        total_goal = 0
        total_scenes = 0

        def folder_totals(node: BinderNode) -> tuple[int, int, int]:
            sc = 0
            wd = 0
            gl = 0
            for ch in node.children:
                if ch.node_type == "folder":
                    cs, cw, cg = folder_totals(ch)
                    sc += cs
                    wd += cw
                    gl += cg
                elif ch.path:
                    full = self._binder._resolve_safe_node_path(ch.path)
                    if full is not None and full.exists() and full.is_file():
                        note = self._ws.load_note(full)
                        if not note.evicted:
                            sc += 1
                            wd += note.word_count
                            gl += max(0, _safe_int(note.meta.get("word_goal"), 0))
            return sc, wd, gl

        def walk(nodes: list[BinderNode], depth: int) -> None:
            nonlocal total_words, total_goal, total_scenes
            for node in nodes:
                if node.node_type == "folder":
                    sc, wd, gl = folder_totals(node)
                    rows.append(
                        _OutlinerRow(
                            node_id=node.id,
                            node_type="folder",
                            title=node.title,
                            depth=depth,
                            path=None,
                            status="",
                            pov="",
                            words=wd,
                            goal=gl,
                            synopsis=f"Chapter / folder with {sc} scene(s)",
                            scene_count=sc,
                        )
                    )
                    walk(node.children, depth + 1)
                elif node.path:
                    full = self._binder._resolve_safe_node_path(node.path)
                    status = ""
                    pov = ""
                    words = 0
                    goal = 0
                    synopsis = ""
                    if full is not None and full.exists() and full.is_file():
                        note = self._ws.load_note(full)
                        if not note.evicted:
                            status = str(note.meta.get("status") or "").strip()
                            pov = str(note.meta.get("pov") or "").strip()
                            words = note.word_count
                            goal = max(0, _safe_int(note.meta.get("word_goal"), 0))
                            synopsis = str(note.meta.get("synopsis") or "").strip()
                            total_words += words
                            total_goal += goal
                            total_scenes += 1
                    rows.append(
                        _OutlinerRow(
                            node_id=node.id,
                            node_type="file",
                            title=node.title,
                            depth=depth,
                            path=full,
                            status=status,
                            pov=pov,
                            words=words,
                            goal=goal,
                            synopsis=synopsis,
                        )
                    )

        walk(self._binder.draft, 0)
        return rows, total_scenes, total_words, total_goal

    def _format_row(self, row: _OutlinerRow) -> str:
        indent = "  " * row.depth
        if row.node_type == "folder":
            meter = _goal_bar(row.words, row.goal)
            return f"{indent}▸ {row.title}   ({row.scene_count} scenes · {meter})"
        st = f"[{row.status}]" if row.status else "[—]"
        pv = f"POV: {row.pov}" if row.pov else "POV: —"
        meter = _goal_bar(row.words, row.goal)
        title_col = row.title[:30].ljust(30)
        return f"{indent}• {title_col}  {st:10}  {pv:18}  {meter}"

    async def _reload(self, select_node_id: str | None = None) -> None:
        self._rows, total_scenes, total_words, total_goal = self._collect_rows()
        lv = self.query_one("#outliner-list", ListView)
        await lv.clear()

        summary_meter = _goal_bar(total_words, total_goal, width=10)
        self.query_one("#outliner-summary", Static).update(
            f"Draft: {total_scenes} scene(s)  ·  {summary_meter}"
        )

        if not self._rows:
            await lv.append(ListItem(Label("  (Draft Binder is empty — press Ctrl-K N to add a scene)", markup=False)))
            self.query_one("#outliner-detail", Static).update("")
            return

        target_idx = 0
        for idx, row in enumerate(self._rows):
            await lv.append(ListItem(Label(self._format_row(row), markup=False)))
            if select_node_id and row.node_id == select_node_id:
                target_idx = idx
        lv.index = target_idx
        lv.focus()
        self._update_detail()

    def _selected_row(self) -> _OutlinerRow | None:
        lv = self.query_one("#outliner-list", ListView)
        idx = lv.index
        if idx is None or idx < 0 or idx >= len(self._rows):
            return None
        return self._rows[idx]

    def _update_detail(self) -> None:
        row = self._selected_row()
        detail = self.query_one("#outliner-detail", Static)
        if row is None:
            detail.update("")
            return
        if row.node_type == "folder":
            detail.update(f"Folder: {row.title} — {row.scene_count} scene(s), {row.words:,} words")
            return
        syn = row.synopsis if row.synopsis else "(no synopsis — add synopsis: in YAML Properties Ctrl-K Y)"
        detail.update(f"Synopsis: {syn}")

    def on_list_view_highlighted(self, _event: ListView.Highlighted) -> None:
        self._update_detail()

    def on_list_view_selected(self, _event: ListView.Selected) -> None:
        row = self._selected_row()
        if row is not None and row.node_type == "file" and row.path is not None:
            self.dismiss({"action": "open_main", "path": row.path, "reordered": self._reordered})

    async def on_key(self, event: events.Key) -> None:
        key = event.key.lower()
        row = self._selected_row()
        if row is None:
            return
        if key in ("u", "shift+up"):
            if self._binder.move_node(row.node_id, "up"):
                self._reordered = True
                await self._reload(select_node_id=row.node_id)
            event.prevent_default()
            event.stop()
            return
        if key in ("j", "shift+down"):
            if self._binder.move_node(row.node_id, "down"):
                self._reordered = True
                await self._reload(select_node_id=row.node_id)
            event.prevent_default()
            event.stop()
            return
        if key == "r" and row.node_type == "file" and row.path is not None:
            self.dismiss({"action": "open_reference", "path": row.path, "reordered": self._reordered})
            event.prevent_default()
            event.stop()
            return

    def action_cancel(self) -> None:
        self.dismiss({"action": "close", "reordered": self._reordered})
