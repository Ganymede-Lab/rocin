"""Shared modal primitives, theme inheritance, prompts, confirmations, and export openers."""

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

from rocin.core import Workspace
from rocin.core.io_utils import friendly_display_path
from rocin.tui.themes import THEME_ORDER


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


def _coerce_yaml_input(raw: str) -> Any:
    low = raw.strip().lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", raw.strip()):
        return int(raw.strip())
    return raw
