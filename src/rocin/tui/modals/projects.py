"""Project switcher, default storage root selector, and first-run Welcome modals."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Input, Label, ListItem, ListView, Static

from rocin.core.io_utils import short_home_path as _short_home_path
from rocin.core.workspace import (
    create_project,
    describe_storage_root,
    list_linked_projects,
    list_projects,
    load_local_settings,
    looks_like_path,
    unlink_external_project,
)
from rocin.tui.modals.base import _ThemedModal


@dataclass(frozen=True)
class _ProjectEntry:
    kind: Literal["global", "project", "external"]
    label: str
    project_name: str | None = None
    ext_path: Path | None = None
    is_active: bool = False


class ProjectModal(_ThemedModal):
    """Switch active Rocin project, open/link external folders or Git repos, or change default storage."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        active_project: str | None,
        active_external_dir: Path | None = None,
        root_dir: Path | None = None,
    ) -> None:
        super().__init__()
        self._active = active_project
        self._active_ext = active_external_dir.resolve() if active_external_dir is not None else None
        self._root_dir = root_dir
        self._entries: list[_ProjectEntry] = []

    def _build_entries(self) -> list[_ProjectEntry]:
        entries: list[_ProjectEntry] = []
        is_global = self._active is None and self._active_ext is None
        entries.append(
            _ProjectEntry(
                kind="global",
                label=f"global{'  (active)' if is_global else ''}",
                project_name=None,
                is_active=is_global,
            )
        )
        for name in list_projects(self._root_dir):
            is_cur = self._active_ext is None and name == self._active
            entries.append(
                _ProjectEntry(
                    kind="project",
                    label=f"{name}{'  (active)' if is_cur else ''}",
                    project_name=name,
                    is_active=is_cur,
                )
            )
        for ext_path in list_linked_projects(self._root_dir):
            is_cur = self._active_ext is not None and ext_path == self._active_ext
            git_tag = " · git" if (ext_path / ".git").exists() else ""
            marker = "  (active)" if is_cur else ""
            entries.append(
                _ProjectEntry(
                    kind="external",
                    label=f"{ext_path.name}  [{_short_home_path(ext_path)}{git_tag}]{marker}",
                    ext_path=ext_path,
                    is_active=is_cur,
                )
            )
        return entries

    def compose(self) -> ComposeResult:
        storage_label = describe_storage_root(self._root_dir)
        with Vertical(classes="modal-box"):
            yield Label("Projects — Switch, Link Folder, or Create", classes="modal-title", markup=False)
            yield Static(f"Default Storage: {storage_label}", id="proj-storage-line", markup=False)
            yield Static("Existing & Linked Projects (↑/↓ + Enter to switch)", classes="field-label", markup=False)
            yield ListView(id="proj-list", classes="modal-list")
            yield Static(
                "Create New Project (slug) or Open Folder Path (e.g. ~/repos/my-novel)",
                classes="field-label",
                markup=False,
            )
            yield Input(placeholder="e.g. winter-crown  or  ~/repos/my-novel", id="proj-new")
            yield Static("", id="proj-error", classes="modal-error hidden", markup=False)
            yield Static(
                "[Enter] Open · [O] Open/Link Folder · [U] Unlink · [S] Storage · [Esc] Cancel",
                classes="modal-hint",
                markup=False,
            )

    async def _refresh_list(self) -> None:
        self._entries = self._build_entries()
        lv = self.query_one("#proj-list", ListView)
        await lv.clear()
        active_idx = 0
        for idx, entry in enumerate(self._entries):
            await lv.append(ListItem(Label(entry.label, markup=False)))
            if entry.is_active:
                active_idx = idx
        if self._entries:
            lv.index = active_idx

    async def on_mount(self) -> None:
        self._apply_active_theme()
        await self._refresh_list()
        self.query_one("#proj-list", ListView).focus()

    async def on_key(self, event: events.Key) -> None:
        inp = self.query_one("#proj-new", Input)
        if inp.has_focus:
            return
        key = event.key.lower()
        if key == "o":
            self.dismiss({"action": "open_folder", "path": None})
            event.prevent_default()
            event.stop()
            return
        if key == "s":
            self.dismiss({"action": "storage"})
            event.prevent_default()
            event.stop()
            return
        if key == "u":
            lv = self.query_one("#proj-list", ListView)
            if lv.index is not None and 0 <= lv.index < len(self._entries):
                entry = self._entries[lv.index]
                if entry.kind == "external" and entry.ext_path is not None:
                    unlink_external_project(entry.ext_path, root_dir=self._root_dir)
                    await self._refresh_list()
                    err = self.query_one("#proj-error", Static)
                    err.update(f"Unlinked '{entry.ext_path.name}' (files on disk kept untouched).")
                    err.remove_class("hidden")
            event.prevent_default()
            event.stop()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#proj-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._entries):
            entry = self._entries[lv.index]
            if entry.kind == "global":
                self.dismiss({"action": "switch_managed", "project": None})
            elif entry.kind == "project":
                self.dismiss({"action": "switch_managed", "project": entry.project_name})
            elif entry.kind == "external" and entry.ext_path is not None:
                self.dismiss({"action": "open_folder", "path": str(entry.ext_path)})

    def on_input_submitted(self, event: Input.Submitted) -> None:
        raw = event.value.strip()
        if not raw:
            return
        if looks_like_path(raw):
            self.dismiss({"action": "open_folder", "path": raw})
            return
        try:
            ws = create_project(raw, root_dir=self._root_dir)
        except (ValueError, FileExistsError) as exc:
            err = self.query_one("#proj-error", Static)
            err.update(str(exc))
            err.remove_class("hidden")
            return
        self.dismiss({"action": "switch_managed", "project": ws.project})

    def action_cancel(self) -> None:
        self.dismiss(None)


class StorageModal(_ThemedModal):
    """Choose Rocin's default workspace storage root (Auto, Local ~/Rocin, iCloud Drive, or Custom)."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("1", "pick_auto", "Auto"),
        ("2", "pick_local", "Local"),
        ("3", "pick_icloud", "iCloud"),
        ("4", "pick_custom", "Custom"),
    ]

    _OPTIONS = [
        ("auto", "[1] Auto  (iCloud Drive on macOS, ~/Rocin on Linux)"),
        ("local", "[2] Local folder  (~/Rocin — no iCloud Drive)"),
        ("icloud", "[3] iCloud Drive  (iCloud Drive/Scribe)"),
        ("custom", "[4] Custom default folder..."),
    ]

    def compose(self) -> ComposeResult:
        cur_mode = load_local_settings().get("storage_mode", "auto")
        env_note = (
            "Note: ROCIN_DIR is set in this shell and overrides the default root."
            if (os.environ.get("ROCIN_DIR") or os.environ.get("SCRIBE_DIR"))
            else f"Current mode: {cur_mode}  ({describe_storage_root()})"
        )
        with Vertical(classes="modal-box"):
            yield Label("Default Storage Location", classes="modal-title", markup=False)
            yield Static(env_note, markup=False)
            yield ListView(id="storage-list", classes="modal-list")
            yield Static(
                "[1-4 / Enter] Choose · [Esc] Cancel",
                classes="modal-hint",
                markup=False,
            )

    async def on_mount(self) -> None:
        self._apply_active_theme()
        cur_mode = load_local_settings().get("storage_mode", "auto")
        lv = self.query_one("#storage-list", ListView)
        sel_idx = 0
        for idx, (mode, label) in enumerate(self._OPTIONS):
            await lv.append(ListItem(Label(label, markup=False)))
            if mode == cur_mode:
                sel_idx = idx
        lv.index = sel_idx
        lv.focus()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#storage-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._OPTIONS):
            self.dismiss(self._OPTIONS[lv.index][0])

    def action_pick_auto(self) -> None:
        self.dismiss("auto")

    def action_pick_local(self) -> None:
        self.dismiss("local")

    def action_pick_icloud(self) -> None:
        self.dismiss("icloud")

    def action_pick_custom(self) -> None:
        self.dismiss("custom")

    def action_cancel(self) -> None:
        self.dismiss(None)


class WelcomeModal(_ThemedModal):
    """First-run onboarding modal offering the Don Quixote example, new project, or external folder/Git repo."""

    BINDINGS = [
        ("escape", "choose_blank", "Blank workspace"),
        ("1", "choose_demo", "Open example project"),
        ("2", "choose_new", "Create new project"),
        ("3", "choose_folder", "Open folder or Git repo"),
        ("4", "choose_blank", "Blank workspace"),
    ]

    _CHOICES = [
        ("demo", "[1] Open Don Quixote example (la-mancha)  [Recommended]"),
        ("new_project", "[2] Create a new project  (start your own book)"),
        ("open_folder", "[3] Open an existing folder or Git repo"),
        ("blank", "[4] Continue in blank global workspace"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label("Welcome to Rocin", classes="modal-title", markup=False)
            yield Static(
                "Everything in Rocin lives as plain-text Markdown + YAML. "
                "How would you like to get started?",
                markup=False,
            )
            yield ListView(id="welcome-list", classes="modal-list")
            yield Static(
                "[1-4 / Enter] Choose · [Esc] Blank · Ctrl-K P switches projects",
                classes="modal-hint",
                markup=False,
            )

    async def on_mount(self) -> None:
        self._apply_active_theme()
        lv = self.query_one("#welcome-list", ListView)
        for _, label in self._CHOICES:
            await lv.append(ListItem(Label(label, markup=False)))
        lv.index = 0
        lv.focus()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#welcome-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._CHOICES):
            self.dismiss(self._CHOICES[lv.index][0])

    def action_choose_demo(self) -> None:
        self.dismiss("demo")

    def action_choose_new(self) -> None:
        self.dismiss("new_project")

    def action_choose_folder(self) -> None:
        self.dismiss("open_folder")

    def action_choose_blank(self) -> None:
        self.dismiss("blank")
