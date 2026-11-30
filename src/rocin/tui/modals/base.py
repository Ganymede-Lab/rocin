"""Shared base modal helpers and lightweight dialogs for Rocin."""

from __future__ import annotations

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

from rocin.core import Workspace, create_project, list_projects


def friendly_display_path(path: Path) -> str:
    """Format macOS iCloud Drive paths cleanly as 'iCloud Drive/...' for Finder clarity."""
    text = str(path)
    marker = "/Library/Mobile Documents/com~apple~CloudDocs/"
    if marker in text:
        return "iCloud Drive/" + text.split(marker, 1)[1]
    return text


def open_exported_file(workspace: Workspace, path: Path, reveal: bool = False) -> tuple[bool, str]:
    """Safely open or reveal an exported file inside workspace.exports_dir."""
    try:
        resolved = workspace.ensure_inside_workspace(path, allow_global_templates=False)
        exports_resolved = workspace.exports_dir.resolve()
        if exports_resolved not in resolved.parents:
            return False, "Refusing to open file outside exports/."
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


class ProjectModal(_ThemedModal):
    """Switch active Rocin project or create a new one."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, active_project: str | None) -> None:
        super().__init__()
        self._active = active_project
        self._choices: list[str] = ["global", *list_projects()]

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-box"):
            yield Label("Projects — Switch or Create", classes="modal-title", markup=False)
            yield Static("Existing Projects (↑/↓ + Enter to switch)", classes="field-label", markup=False)
            yield ListView(id="proj-list", classes="modal-list")
            yield Static("Create New Project (lowercase letters, digits, hyphens)", classes="field-label", markup=False)
            yield Input(placeholder="e.g. winter-crown", id="proj-new")
            yield Static("", id="proj-error", classes="modal-error hidden", markup=False)
            yield Static(
                "↑/↓ + Enter select existing · Tab + type name + Enter create new · Esc cancel",
                classes="modal-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self._apply_active_theme()
        lv = self.query_one("#proj-list", ListView)
        for idx, name in enumerate(self._choices):
            is_cur = (name == "global" and self._active is None) or (name == self._active)
            marker = "  (active)" if is_cur else ""
            lv.append(ListItem(Label(f"{name}{marker}", markup=False)))
            if is_cur:
                lv.index = idx
        lv.focus()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        lv = self.query_one("#proj-list", ListView)
        if lv.index is not None and 0 <= lv.index < len(self._choices):
            self.dismiss(self._choices[lv.index])

    def on_input_submitted(self, event: Input.Submitted) -> None:
        raw = event.value.strip()
        if not raw:
            return
        try:
            ws = create_project(raw)
        except (ValueError, FileExistsError) as exc:
            err = self.query_one("#proj-error", Static)
            err.update(str(exc))
            err.remove_class("hidden")
            return
        self.dismiss(ws.project)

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
    """First-run onboarding modal offering the Don Quixote example project or a fresh start."""

    BINDINGS = [
        ("escape", "choose_blank", "Blank workspace"),
        ("1", "choose_demo", "Open example project"),
        ("2", "choose_new", "Create new project"),
        ("3", "choose_blank", "Blank workspace"),
    ]

    _CHOICES = [
        ("demo", "[1] Open Don Quixote example (la-mancha)  [Recommended]"),
        ("new_project", "[2] Create a new project  (start your own book)"),
        ("blank", "[3] Continue in blank global workspace"),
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
                "[1-3 / Enter] Choose · [Esc] Blank · Ctrl-K P switches projects",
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
