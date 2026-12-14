"""Shared base modal helpers and lightweight dialogs for Rocin."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Label, ListItem, ListView, Static

from rocin.core import (
    Workspace,
    create_project,
    describe_storage_root,
    list_linked_projects,
    list_projects,
    load_local_settings,
    looks_like_path,
    unlink_external_project,
)


def friendly_display_path(path: Path) -> str:
    """Format macOS iCloud Drive paths cleanly as 'iCloud Drive/...' for Finder clarity."""
    text = str(path)
    marker = "/Library/Mobile Documents/com~apple~CloudDocs/"
    if marker in text:
        return "iCloud Drive/" + text.split(marker, 1)[1]
    return text


ALLOWED_EXPORT_EXTENSIONS = frozenset({".md", ".html", ".pdf", ".docx", ".epub"})


def open_exported_file(workspace: Workspace, path: Path, reveal: bool = False) -> tuple[bool, str]:
    """Safely open or reveal an exported file inside workspace.exports_dir."""
    try:
        if workspace.exports_dir.is_symlink():
            return False, "Refusing to open file inside symlinked exports/."
        resolved = workspace.ensure_inside_workspace(path, allow_global_templates=False)
        exports_resolved = workspace.exports_dir.resolve()
        if exports_resolved not in resolved.parents:
            return False, "Refusing to open file outside exports/."
        if resolved.suffix.lower() not in ALLOWED_EXPORT_EXTENSIONS:
            return False, f"Refusing to launch unexpected export file type: {resolved.suffix or '(none)'}"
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

    def on_mount(self) -> None:
        self._apply_active_theme()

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


def _short_home_path(path: Path) -> str:
    text = str(path)
    home = str(Path.home())
    if text.startswith(home):
        return "~" + text[len(home) :]
    return text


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
        self._entries: list[tuple[str, str, Path | None]] = []  # (kind, label, ext_path)

    def _build_entries(self) -> list[tuple[str, str, Path | None]]:
        entries: list[tuple[str, str, Path | None]] = []
        is_global = self._active is None and self._active_ext is None
        entries.append(("global", f"global{'  (active)' if is_global else ''}", None))
        for name in list_projects(self._root_dir):
            is_cur = self._active_ext is None and name == self._active
            entries.append(("project", f"{name}{'  (active)' if is_cur else ''}", None))
        for ext_path in list_linked_projects(self._root_dir):
            is_cur = self._active_ext is not None and ext_path == self._active_ext
            git_tag = " · git" if (ext_path / ".git").exists() else ""
            marker = "  (active)" if is_cur else ""
            entries.append(
                (
                    "external",
                    f"{ext_path.name}  [{_short_home_path(ext_path)}{git_tag}]{marker}",
                    ext_path,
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

    def _refresh_list(self) -> None:
        self._entries = self._build_entries()
        lv = self.query_one("#proj-list", ListView)
        lv.clear()
        active_idx = 0
        for idx, (_, label, _) in enumerate(self._entries):
            lv.append(ListItem(Label(label, markup=False)))
            if "(active)" in label:
                active_idx = idx
        if self._entries:
            lv.index = active_idx

    def on_mount(self) -> None:
        self._apply_active_theme()
        self._refresh_list()
        self.query_one("#proj-list", ListView).focus()

    def on_key(self, event: events.Key) -> None:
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
                kind, _, ext_path = self._entries[lv.index]
                if kind == "external" and ext_path is not None:
                    unlink_external_project(ext_path, root_dir=self._root_dir)
                    self._refresh_list()
                    err = self.query_one("#proj-error", Static)
                    err.update(f"Unlinked '{ext_path.name}' (files on disk kept untouched).")
                    err.remove_class("hidden")
            event.prevent_default()
            event.stop()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#proj-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._entries):
            kind, label, ext_path = self._entries[lv.index]
            if kind == "global":
                self.dismiss({"action": "switch_managed", "project": None})
            elif kind == "project":
                clean = label.replace("  (active)", "")
                self.dismiss({"action": "switch_managed", "project": clean})
            elif kind == "external" and ext_path is not None:
                self.dismiss({"action": "open_folder", "path": str(ext_path)})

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

    def on_mount(self) -> None:
        self._apply_active_theme()
        cur_mode = load_local_settings().get("storage_mode", "auto")
        lv = self.query_one("#storage-list", ListView)
        sel_idx = 0
        for idx, (mode, label) in enumerate(self._OPTIONS):
            lv.append(ListItem(Label(label, markup=False)))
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

    def on_mount(self) -> None:
        self._apply_active_theme()
        lv = self.query_one("#welcome-list", ListView)
        for _, label in self._CHOICES:
            lv.append(ListItem(Label(label, markup=False)))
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


def _coerce_yaml_input(raw: str) -> Any:
    low = raw.strip().lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", raw.strip()):
        return int(raw.strip())
    return raw
