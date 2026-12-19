"""Snapshot history, Manuscript Compile, and Trash recovery modals."""

from __future__ import annotations

from pathlib import Path

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.suggester import SuggestFromList
from textual.widgets import Input, Label, ListItem, ListView, Static

from rocin.core import (
    Snapshot,
    TrashedNote,
    Workspace,
    compile_manuscript,
    create_snapshot,
    detect_compile_backends,
    diff_snapshot,
    list_snapshots,
    restore_snapshot,
)
from rocin.tui.modals.base import (
    ConfirmModal,
    _ThemedModal,
    friendly_display_path,
    open_exported_file,
)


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
            try:
                diff_text = diff_snapshot(self._snapshots[index], self._note_path, workspace=self._ws)
            except (OSError, ValueError) as exc:
                self.query_one("#snap-diff", Static).update(f"(Snapshot unavailable: {exc})")
                return
            if not diff_text.strip():
                diff_text = "(Identical to current draft)"
            self.query_one("#snap-diff", Static).update(diff_text)

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        lv = self.query_one("#snap-list", ListView)
        if lv.index is not None:
            self._show_diff(lv.index)

    async def action_new_snap(self) -> None:
        try:
            snap = create_snapshot(self._ws, self._note_path, label="manual")
        except (OSError, ValueError) as exc:
            self.query_one("#snap-diff", Static).update(f"Snapshot failed: {exc}")
            return
        await self._reload()
        self.query_one("#snap-diff", Static).update(f"Created snapshot: {snap.path.name}")

    def action_restore(self) -> None:
        lv = self.query_one("#snap-list", ListView)
        if lv.index is None or not (0 <= lv.index < len(self._snapshots)):
            return
        snap = self._snapshots[lv.index]
        try:
            backup = restore_snapshot(self._ws, snap, self._note_path)
        except (OSError, ValueError) as exc:
            self.query_one("#snap-diff", Static).update(f"Restore failed: {exc}")
            return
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
        except (ValueError, RuntimeError, OSError) as exc:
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

def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f}KB"
    return f"{num_bytes / (1024 * 1024):.1f}MB"


class TrashModal(_ThemedModal):
    """Browse, restore, permanently delete, or empty archived notes in .trash/."""

    def __init__(self, workspace: Workspace) -> None:
        super().__init__()
        self._ws = workspace
        self._items: list[TrashedNote] = []

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label(f"Trash — {self._ws.name}", classes="modal-title", markup=False)
            yield Static("", id="trash-summary", classes="type-strip", markup=False)
            yield ListView(id="trash-list", classes="modal-list")
            yield Static("", id="trash-detail", classes="modal-hint", markup=False)
            yield Static(
                "↑/↓ select · [R/Enter] Restore · [D] Delete permanently · [E] Empty Trash · Esc close",
                classes="modal-hint",
                markup=False,
            )

    async def on_mount(self) -> None:
        self._apply_active_theme()
        await self._reload()

    async def _reload(self) -> None:
        self._items = self._ws.list_trash()
        lv = self.query_one("#trash-list", ListView)
        await lv.clear()
        total_bytes = sum(i.size_bytes for i in self._items)
        old_count = sum(1 for i in self._items if i.age_days >= 30.0)
        summary = self.query_one("#trash-summary", Static)
        if not self._items:
            summary.update("Trash is empty (0 archived notes).")
            await lv.append(ListItem(Label("  (Trash is empty)", markup=False)))
            self.query_one("#trash-detail", Static).update("")
        else:
            old_note = f" · {old_count} older than 30d" if old_count else ""
            summary.update(
                f"{len(self._items)} archived note(s) · {_format_size(total_bytes)}{old_note}"
            )
            for item in self._items:
                stamp = item.trashed_at[:16].replace("T", " ")
                label = (
                    f"{stamp}  [{item.kind:9}]  {item.title}  "
                    f"({_format_size(item.size_bytes)})"
                )
                await lv.append(ListItem(Label(label, markup=False)))
            lv.index = 0
            self._update_detail(0)
        lv.focus()

    def _selected(self) -> TrashedNote | None:
        if not self._items:
            return None
        lv = self.query_one("#trash-list", ListView)
        idx = lv.index or 0
        if 0 <= idx < len(self._items):
            return self._items[idx]
        return None

    def _update_detail(self, idx: int) -> None:
        detail = self.query_one("#trash-detail", Static)
        if 0 <= idx < len(self._items):
            item = self._items[idx]
            detail.update(
                f"Original location: {item.original_rel_path}  ·  File: .trash/{item.trashed_name}"
            )
        else:
            detail.update("")

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        lv = self.query_one("#trash-list", ListView)
        if lv.index is not None:
            self._update_detail(lv.index)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = self._selected()
        if item is not None:
            self.dismiss(("restore", item.trashed_name))

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)
            return
        if event.key in ("r", "R"):
            item = self._selected()
            if item is not None:
                event.stop()
                self.dismiss(("restore", item.trashed_name))
            return
        if event.key in ("d", "D"):
            item = self._selected()
            if item is None:
                return
            event.stop()

            def on_confirm_del(confirmed: bool | None) -> None:
                if confirmed:
                    self.dismiss(("delete", item.trashed_name))

            self.app.push_screen(
                ConfirmModal(
                    "Permanently Delete Archived Note",
                    f"Permanently delete '{item.title}' ({_format_size(item.size_bytes)}) from .trash/?\n"
                    "This cannot be undone.",
                ),
                on_confirm_del,
            )
            return
        if event.key in ("e", "E"):
            if not self._items:
                return
            event.stop()
            count = len(self._items)
            total_bytes = sum(i.size_bytes for i in self._items)

            def on_confirm_empty(confirmed: bool | None) -> None:
                if confirmed:
                    self.dismiss(("empty", ""))

            self.app.push_screen(
                ConfirmModal(
                    "Empty Trash Permanently",
                    f"Permanently delete all {count} archived note(s) ({_format_size(total_bytes)}) from .trash/?\n"
                    "This cannot be undone.",
                ),
                on_confirm_empty,
            )
