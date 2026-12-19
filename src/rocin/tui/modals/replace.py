"""Project-Wide Find & Replace modal (Ctrl-Q A) with live match preview and snapshot safety."""

from __future__ import annotations

from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Input, Label, ListItem, ListView, Static

from rocin.core.search import ReplaceMatch, apply_project_replace, preview_project_replace
from rocin.core.workspace import Workspace
from rocin.tui.modals.base import ConfirmModal, _ThemedModal


class ProjectReplaceModal(_ThemedModal):
    """Search & replace across project notes with preview, scope toggles, and .snapshots/ backup."""

    BINDINGS = [
        ("escape", "cancel", "Close"),
    ]

    def __init__(self, workspace: Workspace, initial_find: str = "") -> None:
        super().__init__()
        self._ws = workspace
        self._initial_find = initial_find
        self._case_sensitive = False
        self._include_frontmatter = False
        self._scope = "all"  # "all" | "draft"
        self._matches: list[ReplaceMatch] = []

    def _options_line(self) -> str:
        scope_lbl = "Draft Only" if self._scope == "draft" else "All Notes"
        case_lbl = "Case-Sensitive" if self._case_sensitive else "Ignore Case"
        fm_lbl = "Include YAML" if self._include_frontmatter else "Body Only"
        return (
            f"Options:  [F5] Scope: {scope_lbl}   "
            f"[F6] Match: {case_lbl}   "
            f"[F7] Frontmatter: {fm_lbl}"
        )

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-wide"):
            yield Label(f"Project-Wide Find & Replace — {self._ws.name}", classes="modal-title", markup=False)
            yield Static("Find (literal text across notes)", classes="field-label", markup=False)
            yield Input(value=self._initial_find, placeholder="Text to search for...", id="rep-find")
            yield Static("Replace with", classes="field-label", markup=False)
            yield Input(value="", placeholder="Replacement text (empty to delete matches)...", id="rep-replace")
            yield Static(self._options_line(), id="rep-options", classes="type-strip", markup=False)
            yield Static("Type a search term to preview matches.", id="rep-summary", markup=False)
            yield ListView(id="replace-preview", classes="modal-list")
            yield Static(
                "Tab switch field · F5 Scope · F6 Case · F7 YAML · Enter open match / Ctrl-R Replace All (auto-snapshots) · Esc close",
                classes="modal-hint",
                markup=False,
            )

    async def on_mount(self) -> None:
        self._apply_active_theme()
        inp = self.query_one("#rep-find", Input)
        inp.focus()
        if self._initial_find:
            await self._refresh_preview()

    async def _refresh_preview(self) -> None:
        needle = self.query_one("#rep-find", Input).value
        self.query_one("#rep-options", Static).update(self._options_line())
        lv = self.query_one("#replace-preview", ListView)
        summary = self.query_one("#rep-summary", Static)
        await lv.clear()
        if not needle:
            self._matches = []
            summary.update("Type a search term to preview matches.")
            return

        self._matches = preview_project_replace(
            self._ws,
            needle,
            case_sensitive=self._case_sensitive,
            include_frontmatter=self._include_frontmatter,
            scope=self._scope,
        )
        total_hits = sum(m.match_count for m in self._matches)
        if not self._matches:
            summary.update(f'0 matches for "{needle}".')
            await lv.append(ListItem(Label("  (No matching notes)", markup=False)))
            return

        summary.update(
            f'{total_hits} match(es) across {len(self._matches)} note(s) — press Ctrl-R to replace (auto-snapshots first)'
        )
        for m in self._matches[:80]:
            first_snip = f"  L{m.previews[0][0]}: {m.previews[0][1]}" if m.previews else ""
            line = f"[{m.match_count:2d}] {m.note.title} ({m.note.rel_path}){first_snip}"
            await lv.append(ListItem(Label(line, markup=False)))

    async def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "rep-find":
            await self._refresh_preview()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "rep-find":
            self.query_one("#rep-replace", Input).focus()
            return
        if event.input.id == "rep-replace":
            self._prompt_apply_replace()

    def _prompt_apply_replace(self) -> None:
        needle = self.query_one("#rep-find", Input).value
        replacement = self.query_one("#rep-replace", Input).value
        if not needle or not self._matches:
            return
        total_hits = sum(m.match_count for m in self._matches)
        scope_note = "Draft only" if self._scope == "draft" else "all workspace notes"
        fm_note = "including YAML frontmatter" if self._include_frontmatter else "prose body only"

        def on_confirm(confirmed: bool) -> None:
            if not confirmed:
                return
            summary = apply_project_replace(
                self._ws,
                needle,
                replacement,
                case_sensitive=self._case_sensitive,
                include_frontmatter=self._include_frontmatter,
                scope=self._scope,
                create_snapshots=True,
            )
            self.dismiss({"action": "replaced", "summary": summary})

        self.app.push_screen(
            ConfirmModal(
                "Confirm Project-Wide Replace",
                f'Replace {total_hits} occurrence(s) of "{needle}" with "{replacement}" across '
                f"{len(self._matches)} note(s) ({scope_note}, {fm_note})?\n\n"
                "Each modified note will be backed up in .snapshots/ first.",
            ),
            on_confirm,
        )

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        idx = event.list_view.index
        if idx is not None and 0 <= idx < len(self._matches):
            self.dismiss({"action": "open_note", "path": self._matches[idx].note.path})

    async def on_key(self, event: events.Key) -> None:
        if event.key == "f5":
            self._scope = "draft" if self._scope == "all" else "all"
            await self._refresh_preview()
            event.prevent_default()
            event.stop()
            return
        if event.key == "f6":
            self._case_sensitive = not self._case_sensitive
            await self._refresh_preview()
            event.prevent_default()
            event.stop()
            return
        if event.key == "f7":
            self._include_frontmatter = not self._include_frontmatter
            await self._refresh_preview()
            event.prevent_default()
            event.stop()
            return
        if event.key == "ctrl+r":
            self._prompt_apply_replace()
            event.prevent_default()
            event.stop()
            return

    def action_cancel(self) -> None:
        self.dismiss(None)
