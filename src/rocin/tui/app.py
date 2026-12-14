"""Rocin TUI application: WordStar 4.0 keyboard focus + Scrivener Binder."""

from __future__ import annotations

import argparse
import sys
import termios
from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Static, Tree
from textual.widgets.tree import TreeNode

from rocin import __version__
from rocin.core import (
    ActionOutcome,
    Binder,
    BinderNode,
    LedgerBlock,
    NoteSchema,
    Workspace,
    build_papyrus_preset,
    count_backlinks,
    create_demo_project,
    create_project,
    create_snapshot,
    describe_storage_root,
    detect_cwd_project,
    extract_ledger_blocks_with_titles,
    format_papyrus_hud_fields,
    get_workspace,
    init_external_project,
    is_icloud_evicted,
    is_rocin_project_dir,
    link_external_project,
    list_linked_projects,
    list_projects,
    load_config,
    looks_like_path,
    materialize_icloud_file,
    resolve_schema_for_note,
    resolve_wikilink,
    save_config,
    set_storage_root,
    wikilink_at_cursor,
)
from rocin.tui.chords import CHORD_ACTION_MAP, CHORD_PREFIXES, render_help_ribbon
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import (
    CompileModal,
    ConfirmModal,
    LedgerModal,
    LinksModal,
    MoveToFolderModal,
    NewNoteModal,
    PapyrusDeckModal,
    PapyrusWindowBuilderModal,
    ProjectModal,
    PromptModal,
    PropertiesModal,
    QuickOpenModal,
    SnapshotModal,
    StorageModal,
    TrashModal,
    WelcomeModal,
    open_exported_file,
)
from rocin.tui.themes import (
    ROCIN_CSS,
    THEME_LABELS,
    THEME_ORDER,
    next_theme,
    resolve_theme_name,
)


class RocinTree(Tree[Any]):
    """Binder tree that yields WordStar chord keys to RocinApp before handling them."""

    async def _on_key(self, event: events.Key) -> None:
        interceptor = getattr(self.app, "intercept_chord_key", None)
        if interceptor is not None and interceptor(event):
            return
        await super()._on_key(event)


class RocinApp(App[None]):
    """WordStar 4.0-inspired distraction-free TUI word processor with Scrivener Binder."""

    CSS = ROCIN_CSS
    TITLE = "Rocin"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("ctrl+q", "chord_ctrl_q", show=False, priority=True),
    ]

    def __init__(
        self,
        project: str | None = None,
        theme_override: str | None = None,
        base_dir: Path | None = None,
        pending_init_dir: Path | None = None,
    ) -> None:
        super().__init__()
        self.config = load_config()
        self._explicit_project = (
            project is not None or base_dir is not None or pending_init_dir is not None
        )
        self._pending_init_dir: Path | None = (
            Path(pending_init_dir).expanduser() if pending_init_dir is not None else None
        )

        if base_dir is not None:
            self.workspace = get_workspace(base_dir=base_dir)
        elif project is not None:
            if looks_like_path(project):
                self.workspace = get_workspace(base_dir=Path(project))
            else:
                chosen_project = project if project in list_projects() else None
                self.workspace = get_workspace(project=chosen_project)
        elif self._pending_init_dir is not None:
            self.workspace = get_workspace(project=None)
        else:
            cwd_project = detect_cwd_project()
            if cwd_project is not None:
                self.workspace = get_workspace(base_dir=cwd_project)
            else:
                active_ext = self.config.get("active_external_dir")
                ext_path = (
                    Path(str(active_ext)).expanduser()
                    if isinstance(active_ext, str) and active_ext.strip()
                    else None
                )
                if ext_path is not None and not ext_path.is_symlink() and ext_path.is_dir():
                    self.workspace = get_workspace(base_dir=ext_path)
                else:
                    chosen_project = self.config.get("active_project")
                    if chosen_project and chosen_project not in list_projects():
                        chosen_project = None
                    self.workspace = get_workspace(project=chosen_project)

        self.workspace.init()
        self.binder: Binder = Binder(self.workspace)

        self.active_theme: str = resolve_theme_name(
            theme_override or str(self.config.get("theme") or THEME_ORDER[0])
        )
        try:
            self.help_level: int = max(0, min(2, int(self.config.get("help_level", 1))))
        except (TypeError, ValueError):
            self.help_level = 1
        self.show_binder: bool = bool(self.config.get("show_binder", True))
        self.show_reference: bool = bool(self.config.get("show_reference", False))
        self.show_frontmatter: bool = bool(self.config.get("show_frontmatter", False))
        self.show_papyrus_hud: bool = bool(self.config.get("show_papyrus_hud", True))
        self.typewriter_scroll: bool = bool(self.config.get("typewriter_scroll", False))
        self.zen_mode: bool = False
        self._pre_zen_state: tuple[bool, bool, int, bool] = (True, False, 1, True)

        self.pending_prefix: str | None = None
        self.last_search: str = ""
        self._selected_binder_node_id: str | None = None
        self._selected_binder_path: Path | None = None
        self._other_draft_words: int = 0
        self._main_in_draft: bool = False
        self._active_schema: NoteSchema | None = None
        self._active_backlink_count: int = 0
        self._last_compiled_path: Path | None = None

    def compose(self) -> ComposeResult:
        yield Static("", id="status-bar", markup=False)
        yield Static("", id="help-bar", markup=False)
        with Horizontal(id="workspace-row"):
            with Vertical(id="binder-pane"):
                yield Static("", id="binder-header", markup=False)
                yield RocinTree("Binder", id="binder-tree")
            with Vertical(id="editor-shell"):
                with Vertical(id="editor-column"):
                    with Vertical(id="papyrus-hud"):
                        yield Static("", id="papyrus-hud-fields", markup=False)
                        yield Static(
                            "^K Y Props · ^O P Deck · ^Q D Ledger · ^K L Links · ^Q L Follow · ^O Y Hide",
                            id="papyrus-hud-tools",
                            markup=False,
                        )
                    yield RocinEditor(id="main-editor")
            with Vertical(id="reference-pane"):
                yield Static(
                    "Reference Split (Ctrl-Q K to open note)",
                    id="reference-header",
                    markup=False,
                )
                yield RocinEditor(id="reference-editor")
        yield Static(
            "Ready. Press Ctrl-J or F1 to cycle WordStar Help Levels.",
            id="message-bar",
            markup=False,
        )

    def on_mount(self) -> None:
        self._apply_theme()
        self._apply_layout_visibility()
        if self.workspace.is_external and self.workspace.is_git_repo:
            purged = 0
        else:
            purged, _ = self.workspace.apply_trash_retention()
        self._rebuild_binder_tree()
        self._open_initial_document()
        self._refresh_chrome()
        self.set_interval(5.0, self._autosave_tick)
        self.query_one("#main-editor", RocinEditor).focus()
        self._sync_focus_chrome()
        if self._pending_init_dir is not None:
            target = self._pending_init_dir
            self._pending_init_dir = None
            self._open_or_init_external_folder(str(target))
            return
        if self._should_show_welcome():
            self._open_welcome_modal()
            return
        trash_count, _, old_trash = self.workspace.trash_summary()
        if purged > 0:
            self._set_message(f"Trash retention cleaned {purged} archived note(s). Ctrl-K T to view Trash.")
        elif old_trash > 0 or trash_count >= 20:
            self._set_message(
                f"Trash has {trash_count} archived note(s) ({old_trash} >30d) — Ctrl-K T to review or empty."
            )

    # --- State & Visual Refresh ---
    def _save_preferences(self) -> None:
        latest = load_config(self.workspace.root_dir)
        self.config["linked_projects"] = latest.get("linked_projects", self.config.get("linked_projects", []))
        if self.workspace.is_external and self.workspace.external_path is not None:
            self.config["active_project"] = None
            self.config["active_external_dir"] = str(self.workspace.external_path)
        else:
            self.config["active_project"] = self.workspace.project
            self.config["active_external_dir"] = None
        self.config["theme"] = self.active_theme
        self.config["help_level"] = self.help_level
        self.config["show_binder"] = self.show_binder
        self.config["show_reference"] = self.show_reference
        self.config["show_frontmatter"] = self.show_frontmatter
        self.config["show_papyrus_hud"] = self.show_papyrus_hud
        self.config["typewriter_scroll"] = self.typewriter_scroll
        save_config(self.config, root_dir=self.workspace.root_dir)

    def _apply_theme(self) -> None:
        for name in THEME_ORDER:
            self.screen.remove_class(f"theme-{name}")
        self.screen.add_class(f"theme-{self.active_theme}")
        self.query_one("#main-editor", RocinEditor).apply_rocin_theme(self.active_theme)
        self.query_one("#reference-editor", RocinEditor).apply_rocin_theme(self.active_theme)

    def _is_scratchpad_open(self) -> bool:
        editor = self.query_one("#main-editor", RocinEditor)
        if editor.file_path is None:
            return True
        try:
            return editor.file_path.resolve() == self.workspace.scratchpad.resolve()
        except OSError:
            return False

    def _refresh_active_schema(self) -> None:
        editor = self.query_one("#main-editor", RocinEditor)
        if editor.file_path is None or not editor.file_path.exists() or self._is_scratchpad_open():
            self._active_schema = None
            self._active_backlink_count = 0
            return
        note = self.workspace.load_note(editor.file_path)
        self._active_schema = resolve_schema_for_note(self.workspace, note)
        self._active_backlink_count = count_backlinks(self.workspace, note)

    def _apply_layout_visibility(self) -> None:
        binder_pane = self.query_one("#binder-pane")
        ref_pane = self.query_one("#reference-pane")
        help_bar = self.query_one("#help-bar", Static)
        hud = self.query_one("#papyrus-hud")

        binder_pane.set_class(not self.show_binder, "hidden")
        ref_pane.set_class(not self.show_reference, "hidden")
        hide_help = (self.help_level <= 0) and (self.pending_prefix is None)
        help_bar.set_class(hide_help, "hidden")
        hide_hud = (not self.show_papyrus_hud) or self.zen_mode or self._is_scratchpad_open()
        hud.set_class(hide_hud, "hidden")

        editor = self.query_one("#main-editor", RocinEditor)
        editor.typewriter_scroll = self.typewriter_scroll

    def _set_message(self, text: str) -> None:
        self.query_one("#message-bar", Static).update(text)

    def _recompute_draft_words(self) -> None:
        editor = self.query_one("#main-editor", RocinEditor)
        draft_paths = self.binder.draft_paths()
        if editor.file_path is not None and editor.file_path.resolve() in draft_paths:
            self._main_in_draft = True
            self._other_draft_words = self.binder.draft_word_count(exclude_path=editor.file_path)
        else:
            self._main_in_draft = False
            self._other_draft_words = self.binder.draft_word_count()

    def _active_pane_name(self) -> str:
        if not self.is_mounted:
            return "PAPYRUS"
        if self.query_one("#binder-tree", RocinTree).has_focus:
            return "BINDER"
        if self.query_one("#reference-editor", RocinEditor).has_focus:
            return "REF"
        return "PAPYRUS"

    def _sync_focus_chrome(self) -> None:
        if not self.is_mounted:
            return
        pane = self._active_pane_name()
        self.query_one("#binder-pane").set_class(pane == "BINDER", "pane-active")
        self.query_one("#editor-shell").set_class(pane == "PAPYRUS", "pane-active")
        self.query_one("#reference-pane").set_class(pane == "REF", "pane-active")
        self._refresh_chrome()

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        self._sync_focus_chrome()

    def on_descendant_blur(self, event: events.DescendantBlur) -> None:
        self._sync_focus_chrome()

    def on_click(self, event: events.Click) -> None:
        if (
            event.widget is not None
            and event.widget.id == "message-bar"
            and self._last_compiled_path is not None
            and self._last_compiled_path.exists()
        ):
            _, msg = open_exported_file(self.workspace, self._last_compiled_path, reveal=False)
            self._set_message(msg)

    def _refresh_chrome(self) -> None:
        editor = self.query_one("#main-editor", RocinEditor)
        row, col = editor.cursor_location
        mod = " *MOD" if editor.dirty else ""
        conflict = " !CONFLICT" if editor.conflict_mtime_ns is not None else ""
        status = f" [{editor.doc_status}]" if editor.doc_status else ""
        fm_tag = " [YAML]" if editor.show_frontmatter else ""
        tw_tag = " [TW]" if editor.typewriter_scroll else ""
        proj_label = self.workspace.name
        pane = self._active_pane_name()
        scene_words = editor.word_count
        if self._main_in_draft:
            total_draft = self._other_draft_words + scene_words
            word_display = f"{scene_words:,}w / {total_draft:,}w"
        else:
            word_display = f"{scene_words:,}w (Draft: {self._other_draft_words:,}w)"
        bar = (
            f" ROCIN [{pane}]  {proj_label} ▸ {editor.doc_title}{status}{fm_tag}{tw_tag}   "
            f"Ln {row + 1}  Col {col + 1}   {word_display}{mod}{conflict}"
        )
        self.query_one("#status-bar", Static).update(bar)

        help_text = render_help_ribbon(self.help_level, self.pending_prefix)
        help_bar = self.query_one("#help-bar", Static)
        help_bar.update(help_text)
        help_bar.set_class(not bool(help_text), "hidden")

        binder_prefix = "● BINDER" if pane == "BINDER" else "BINDER"
        git_suffix = " [git]" if (self.workspace.is_external and self.workspace.is_git_repo) else ""
        self.query_one("#binder-header", Static).update(f"{binder_prefix} · {proj_label}{git_suffix}")
        ref = self.query_one("#reference-editor", RocinEditor)
        ref_mod = " *MOD" if ref.dirty else ""
        ref_title = ref.doc_title if ref.file_path else "Empty (Ctrl-Q K to open)"
        ref_prefix = "● REF" if pane == "REF" else "REF"
        self.query_one("#reference-header", Static).update(f"{ref_prefix} ▸ {ref_title}{ref_mod}")

        hud = self.query_one("#papyrus-hud")
        hide_hud = (not self.show_papyrus_hud) or self.zen_mode or self._is_scratchpad_open()
        hud.set_class(hide_hud, "hidden")
        if not hide_hud:
            schema = self._active_schema or NoteSchema(kind="note", title="Properties", fields=[])
            hud_text = format_papyrus_hud_fields(schema, editor.meta, word_count=scene_words)
            self.query_one("#papyrus-hud-fields", Static).update(hud_text)
            links_label = (
                f"^K L Links ({self._active_backlink_count})"
                if self._active_backlink_count > 0
                else "^K L Links"
            )
            self.query_one("#papyrus-hud-tools", Static).update(
                f"^K Y Props · ^O P Deck · ^Q D Ledger · {links_label} · ^Q L Follow · ^O Y Hide"
            )

    # --- Binder Tree ---
    def _rebuild_binder_tree(self, select_node_id: str | None = None) -> None:
        self.binder.load()
        tree = self.query_one("#binder-tree", Tree)
        target_id = select_node_id if select_node_id is not None else self._selected_binder_node_id
        target_tree_node: TreeNode[Any] | None = None

        tree.clear()
        tree.show_root = False
        root = tree.root

        draft_label = "Draft" if self.workspace.is_project else "Entries"
        draft_branch = root.add(draft_label, data={"kind": "draft_root"}, expand=True)

        def add_binder_nodes(parent: TreeNode[Any], nodes: list[BinderNode]) -> None:
            nonlocal target_tree_node
            for bnode in nodes:
                if bnode.node_type == "folder":
                    branch = parent.add(
                        Text(f"▸ {bnode.title}"),
                        data={"kind": "folder", "id": bnode.id},
                        expand=True,
                    )
                    if target_id and bnode.id == target_id:
                        target_tree_node = branch
                    add_binder_nodes(branch, bnode.children)
                elif bnode.path:
                    full = self.workspace.base_dir / bnode.path
                    bullet = "☁" if is_icloud_evicted(full) else "•"
                    leaf = parent.add_leaf(
                        Text(f"{bullet} {bnode.title}"),
                        data={"kind": "draft_file", "id": bnode.id, "path": full},
                    )
                    if target_id and bnode.id == target_id:
                        target_tree_node = leaf

        add_binder_nodes(draft_branch, self.binder.draft)

        for section_label, files in self.binder.reference_sections():
            sec_branch = root.add(Text(section_label), data={"kind": "ref_section"}, expand=False)
            for fpath in files:
                note = self.workspace.load_note(fpath)
                bullet = "☁" if note.evicted else "•"
                sec_branch.add_leaf(
                    Text(f"{bullet} {note.title}"),
                    data={"kind": "ref_file", "path": fpath},
                )

        scratch_bullet = "☁" if is_icloud_evicted(self.workspace.scratchpad) else "•"
        root.add_leaf(
            Text(f"{scratch_bullet} Scratchpad"),
            data={"kind": "scratchpad", "path": self.workspace.scratchpad},
        )
        trash_count = len(self.workspace.list_trash())
        if trash_count > 0:
            root.add_leaf(
                Text(f"• Trash ({trash_count})"),
                data={"kind": "trash"},
            )
        root.expand()

        if target_tree_node is not None:
            self._selected_binder_node_id = target_id
            tree.move_cursor(target_tree_node)
        self._recompute_draft_words()

    def _open_initial_document(self) -> None:
        flat = [p for _, _, p in self.binder.flatten_draft_for_compile() if p is not None and p.exists()]
        if flat:
            self._open_in_main(flat[0])
            return
        notes = sorted(
            (n for n in self.workspace.iter_notes() if not n.evicted),
            key=lambda n: n.mtime,
            reverse=True,
        )
        if notes:
            self._open_in_main(notes[0].path)
            return
        if (
            self.workspace.scratchpad.exists() and not is_icloud_evicted(self.workspace.scratchpad)
        ) or materialize_icloud_file(self.workspace.scratchpad, timeout=2.0):
            self._open_in_main(self.workspace.scratchpad)
        else:
            self._set_message("Notes are currently offloaded in iCloud. Download in Finder to edit.")

    def _ensure_local_file(self, path: Path) -> bool:
        if is_icloud_evicted(path):
            self._set_message(f"Downloading {path.name} from iCloud...")
            if materialize_icloud_file(path):
                self._rebuild_binder_tree()
                return True
            self._set_message(
                f"'{path.name}' is offloaded in iCloud (offline). Download in Finder to edit."
            )
            return False
        if path.exists():
            return True
        self._set_message(f"File not found: {path.name}")
        return False

    def _open_in_main(self, path: Path) -> None:
        if not self._ensure_local_file(path):
            return
        editor = self.query_one("#main-editor", RocinEditor)
        if editor.dirty and editor.file_path is not None:
            self._save_editor(editor, force=False)
        editor.load_file(path, show_frontmatter=self.show_frontmatter)
        self._refresh_active_schema()
        self._recompute_draft_words()
        self._apply_layout_visibility()
        self._refresh_chrome()

    def _open_in_reference(self, path: Path) -> None:
        if not self._ensure_local_file(path):
            return
        ref = self.query_one("#reference-editor", RocinEditor)
        if ref.dirty and ref.file_path is not None:
            self._save_editor(ref, force=False)
        ref.load_file(path, show_frontmatter=False)
        self.show_reference = True
        self._apply_layout_visibility()
        self._refresh_chrome()

    def _save_editor(self, editor: RocinEditor, force: bool = False) -> bool:
        if editor.file_path is None:
            return False
        if editor.has_external_change():
            disk_mtime = editor.disk_mtime_ns()
            if editor.conflict_mtime_ns != disk_mtime:
                create_snapshot(self.workspace, editor.file_path, label="external-conflict")
                editor.conflict_mtime_ns = disk_mtime
            if not force:
                self._refresh_chrome()
                self._set_message(
                    f"CONFLICT: {editor.file_path.name} changed externally (disk backed up to .snapshots/). "
                    "Ctrl-K S to save yours · Ctrl-K H to diff/restore."
                )
                return False
        content = editor.serialize_full_text()
        self.workspace.save_note_text(editor.file_path, content)
        had_conflict = editor.conflict_mtime_ns is not None
        editor.mark_saved()
        self._recompute_draft_words()
        if had_conflict:
            self._set_message(
                f"Saved {editor.file_path.name} (external version preserved in .snapshots/)"
            )
        return True

    def _check_external_updates(self, editor: RocinEditor) -> bool:
        """Auto-reload clean editors or snapshot-protect dirty editors on external disk edits."""
        if editor.file_path is None or not editor.has_external_change():
            return False
        if not editor.dirty:
            editor.reload_preserving_cursor()
            self._recompute_draft_words()
            self._refresh_chrome()
            self._set_message(f"Reloaded {editor.file_path.name} (updated externally)")
            return True

        disk_mtime = editor.disk_mtime_ns()
        if editor.conflict_mtime_ns != disk_mtime:
            create_snapshot(self.workspace, editor.file_path, label="external-conflict")
            editor.conflict_mtime_ns = disk_mtime
            self._refresh_chrome()
            self._set_message(
                f"CONFLICT: {editor.file_path.name} changed externally (disk backed up to .snapshots/). "
                "Ctrl-K S to save yours · Ctrl-K H to diff/restore."
            )
        return False

    def _autosave_tick(self) -> None:
        saved = False
        for ed_id in ("#main-editor", "#reference-editor"):
            ed = self.query_one(ed_id, RocinEditor)
            if ed.file_path is None:
                continue
            if ed.has_external_change():
                self._check_external_updates(ed)
                continue
            if ed.dirty:
                saved = self._save_editor(ed, force=False) or saved
        if saved:
            self._refresh_chrome()

    def _active_editor(self) -> RocinEditor:
        ref_ed = self.query_one("#reference-editor", RocinEditor)
        if ref_ed.has_focus and ref_ed.file_path is not None:
            return ref_ed
        return self.query_one("#main-editor", RocinEditor)

    # --- Event Handlers ---
    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted[Any]) -> None:
        data = event.node.data or {}
        self._selected_binder_node_id = data.get("id")
        path = data.get("path")
        self._selected_binder_path = path if isinstance(path, Path) else None

    def on_tree_node_selected(self, event: Tree.NodeSelected[Any]) -> None:
        data = event.node.data or {}
        if data.get("kind") == "trash":
            self.cmd_trash_dialog()
            return
        self._selected_binder_node_id = data.get("id")
        path = data.get("path")
        self._selected_binder_path = path if isinstance(path, Path) else None
        if isinstance(path, Path) and (path.exists() or is_icloud_evicted(path)):
            self._open_in_main(path)
            if path.exists():
                self.query_one("#main-editor", RocinEditor).focus()
                self._set_message(f"Opened {path.name}")

    def on_text_area_changed(self, event: RocinEditor.Changed) -> None:
        self._refresh_chrome()

    def on_text_area_selection_changed(self, event: RocinEditor.SelectionChanged) -> None:
        self._refresh_chrome()

    def intercept_chord_key(self, event: events.Key) -> bool:
        """Intercept WordStar chord keys before TextArea/Tree consume them."""
        if len(self.screen_stack) > 1:
            return False

        key = event.key.lower()

        if key in ("ctrl+j", "f1") and self.pending_prefix is None:
            event.prevent_default()
            event.stop()
            self._cycle_help_level()
            return True

        # Direct single-key pane focus shortcuts (F2 Binder, F3 Editor, F4 Reference)
        if self.pending_prefix is None and key in ("f2", "f3", "f4"):
            event.prevent_default()
            event.stop()
            if key == "f2":
                self.cmd_focus_binder()
            elif key == "f3":
                self.cmd_focus_editor()
            else:
                self.cmd_focus_reference()
            return True

        # Classic WordStar Ctrl-L: Find Next match in active editor
        if self.pending_prefix is None and key == "ctrl+l":
            event.prevent_default()
            event.stop()
            self.cmd_find_next()
            return True

        # Escape from Binder or Reference pane jumps straight back to the main editor
        if key == "escape" and self.pending_prefix is None:
            main_ed = self.query_one("#main-editor", RocinEditor)
            if not main_ed.has_focus:
                event.prevent_default()
                event.stop()
                main_ed.focus()
                self._set_message("Focused Editor.")
                return True

        if self.pending_prefix is not None:
            event.prevent_default()
            event.stop()
            prefix = self.pending_prefix
            self.pending_prefix = None
            if key == "escape":
                self._refresh_chrome()
                self._set_message("Chord cancelled.")
                return True
            second = key.removeprefix("ctrl+")
            action_name = CHORD_ACTION_MAP.get((prefix, second))
            self._refresh_chrome()
            if action_name:
                self._dispatch_chord_action(action_name)
            else:
                self._set_message(f"Unknown chord: {CHORD_PREFIXES[prefix]} {second.upper()}")
            return True

        if key in CHORD_PREFIXES:
            event.prevent_default()
            event.stop()
            self.pending_prefix = key
            self._refresh_chrome()
            self._set_message(f"{CHORD_PREFIXES[key]} — press command key (or Esc to cancel)")
            return True

        return False

    def action_chord_ctrl_q(self) -> None:
        """Override Textual's default Ctrl-Q quit binding so WordStar ^Q chords work."""
        if len(self.screen_stack) > 1:
            return
        if self.pending_prefix is not None:
            prefix = self.pending_prefix
            self.pending_prefix = None
            action_name = CHORD_ACTION_MAP.get((prefix, "q"))
            self._refresh_chrome()
            if action_name:
                self._dispatch_chord_action(action_name)
            else:
                self._set_message(f"Unknown chord: {CHORD_PREFIXES[prefix]} Q")
            return
        self.pending_prefix = "ctrl+q"
        self._refresh_chrome()
        self._set_message("^Q — press command key (or Esc to cancel)")

    def on_key(self, event: events.Key) -> None:
        self.intercept_chord_key(event)

    def _dispatch_chord_action(self, action_name: str) -> None:
        handler = getattr(self, f"cmd_{action_name}", None)
        if handler is not None:
            handler()

    # --- WordStar Chord Commands ---
    def _cycle_help_level(self) -> None:
        self.help_level = (self.help_level + 1) % 3
        self._apply_layout_visibility()
        self._save_preferences()
        self._refresh_chrome()
        self._set_message(f"WordStar Help Level: {self.help_level}")

    def cmd_save_active(self) -> None:
        ed = self._active_editor()
        had_conflict = ed.conflict_mtime_ns is not None or ed.has_external_change()
        if self._save_editor(ed, force=True):
            self._refresh_active_schema()
            self._rebuild_binder_tree()
            self._refresh_chrome()
            if not had_conflict:
                self._set_message(f"Saved {ed.file_path.name if ed.file_path else ''}")
        else:
            self._set_message("Nothing to save.")

    def cmd_save_and_quit(self) -> None:
        self._autosave_tick()
        self._save_preferences()
        self.exit()

    def cmd_quit_app(self) -> None:
        self._autosave_tick()
        self._save_preferences()
        self.exit()

    def cmd_new_note(self, initial_title: str = "", open_in_reference: bool = False) -> None:
        templates = sorted(self.workspace.discover_templates().keys())
        default_tpl = "scene" if (self.workspace.is_project and "scene" in templates) else "entry"

        def on_done(result: dict[str, Any] | None) -> None:
            if not result:
                return
            window_preset = str(result.get("papyrus_window") or "default").strip().lower()
            extra_meta = dict(result.get("extra_meta") or {})
            extra_vars = {k: str(v) for k, v in extra_meta.items()}
            preset_dict = build_papyrus_preset(window_preset, kind=result["template"])
            if preset_dict is not None:
                extra_meta["papyrus"] = preset_dict
            try:
                note = self.workspace.create_note(
                    title=result["title"],
                    template=result["template"],
                    tags=result["tags"],
                    extra_meta=extra_meta or None,
                    extra_vars=extra_vars or None,
                )
            except (ValueError, KeyError) as exc:
                self._set_message(f"Error: {exc}")
                return

            new_node_id: str | None = None
            if note.path.parent.resolve() == self.workspace.draft_dir.resolve():
                parent_id = None
                if self._selected_binder_node_id:
                    sel = self.binder.find_node(self._selected_binder_node_id)
                    if sel and sel.node_type == "folder":
                        parent_id = sel.id
                added = self.binder.add_file(note.path, title=note.title, parent_id=parent_id)
                new_node_id = added.id
            self._rebuild_binder_tree(select_node_id=new_node_id)

            if open_in_reference:
                self._open_in_reference(note.path)
                target_ed = self.query_one("#reference-editor", RocinEditor)
                target_ed.move_cursor_to_body()
                target_ed.focus()
                self._refresh_active_schema()
                self._refresh_chrome()
            else:
                self._open_in_main(note.path)
                target_ed = self.query_one("#main-editor", RocinEditor)
                target_ed.move_cursor_to_body()
                target_ed.focus()
                self._refresh_chrome()

            if window_preset == "custom":
                def on_built(saved: bool | None) -> None:
                    if saved:
                        target_ed.load_file(note.path, show_frontmatter=target_ed.show_frontmatter)
                        target_ed.move_cursor_to_body()
                        self._refresh_active_schema()
                        self._refresh_chrome()
                        self._set_message(f"Created {note.rel_path} with custom Papyrus window (Ctrl-O P)")
                    else:
                        self._set_message(f"Created {note.rel_path}")
                    target_ed.focus()

                self.push_screen(PapyrusWindowBuilderModal(self.workspace, note), on_built)
            elif open_in_reference:
                self._set_message(f"Created {note.rel_path} in Reference Split")
            elif preset_dict is not None:
                self._set_message(f"Created {note.rel_path} with '{window_preset}' Papyrus window (Ctrl-O P)")
            else:
                self._set_message(f"Created {note.rel_path}")

        self.push_screen(
            NewNoteModal(
                templates,
                default_tpl,
                workspace=self.workspace,
                initial_title=initial_title,
            ),
            on_done,
        )

    def cmd_new_folder(self) -> None:
        def on_done(title: str | None) -> None:
            if not title:
                return
            parent_id = None
            if self._selected_binder_node_id:
                sel = self.binder.find_node(self._selected_binder_node_id)
                if sel and sel.node_type == "folder":
                    parent_id = sel.id
            created = self.binder.add_folder(title, parent_id=parent_id)
            self._rebuild_binder_tree(select_node_id=created.id)
            self._set_message(f"Added Binder folder: {title}")

        self.push_screen(
            PromptModal(
                "New Chapter / Part Folder",
                placeholder="e.g. Chapter 1: Winter",
                field_label="Folder name",
            ),
            on_done,
        )

    def _reload_if_open(self, path: Path) -> None:
        target = path.resolve()
        for ed_id in ("#main-editor", "#reference-editor"):
            ed = self.query_one(ed_id, RocinEditor)
            if ed.file_path is not None and ed.file_path.resolve() == target:
                if target.exists():
                    ed.load_file(target, show_frontmatter=ed.show_frontmatter)
                else:
                    ed.clear_document()
        self._refresh_active_schema()

    def cmd_rename_node(self) -> None:
        node = self.binder.find_node(self._selected_binder_node_id) if self._selected_binder_node_id else None
        ref_path = self._selected_binder_path

        if node is None and (ref_path is None or ref_path.resolve() == self.workspace.scratchpad.resolve()):
            self._set_message("Highlight a Binder folder or note first to rename it.")
            return

        current_title = node.title if node is not None else self.workspace.load_note(ref_path).title

        def on_done(new_title: str | None) -> None:
            if not new_title:
                return
            self._autosave_tick()
            try:
                if node is not None:
                    self.binder.rename_node(node.id, new_title)
                    if node.node_type == "file" and node.path:
                        self._reload_if_open(self.workspace.base_dir / node.path)
                    self._rebuild_binder_tree(select_node_id=node.id)
                elif ref_path is not None:
                    self.workspace.rename_note_title(ref_path, new_title)
                    self._reload_if_open(ref_path)
                    self._rebuild_binder_tree()
            except (ValueError, RuntimeError) as exc:
                self._set_message(f"Rename failed: {exc}")
                return
            self._refresh_chrome()
            self._set_message(f"Renamed to '{new_title}'")

        self.push_screen(
            PromptModal("Rename Binder Item", initial=current_title, field_label="New title"),
            on_done,
        )

    def cmd_move_to_folder(self) -> None:
        if not self._selected_binder_node_id:
            self._set_message("Highlight a Draft Binder item first (Ctrl-Q B), then press Ctrl-K M.")
            return
        node = self.binder.find_node(self._selected_binder_node_id)
        if node is None:
            self._set_message("Only Draft Binder items can be moved between folders.")
            return
        folders = self.binder.list_folders(exclude_subtree_of=node.id)

        def on_done(result: dict[str, Any] | None) -> None:
            if result is None:
                return
            target_id = result["target_id"]
            if self.binder.move_into_folder(node.id, target_id):
                self._rebuild_binder_tree(select_node_id=node.id)
                self._set_message(f"Moved '{node.title}'.")
            else:
                self._set_message("Could not move item to that destination.")

        self.push_screen(MoveToFolderModal(node.title, folders), on_done)

    def cmd_trash_node(self) -> None:
        node = self.binder.find_node(self._selected_binder_node_id) if self._selected_binder_node_id else None
        ref_path = self._selected_binder_path

        if node is not None:
            if node.node_type == "folder":
                msg = (
                    f"Remove folder '{node.title}' from the Binder?\n"
                    "Any scenes inside it will be moved up to the parent level (nothing deleted)."
                )
            else:
                backlink_warn = ""
                if node.path:
                    full_preview = self.workspace.base_dir / node.path
                    if full_preview.exists():
                        bl_count = count_backlinks(self.workspace, self.workspace.load_note(full_preview))
                        if bl_count > 0:
                            backlink_warn = f"\nWarning: {bl_count} note(s) currently link to '{node.title}'."
                msg = (
                    f"Move '{node.title}' to .trash/ inside this project?{backlink_warn}\n"
                    "(Recoverable anytime via Ctrl-K T or scribe trash.)"
                )

            def on_confirm(confirmed: bool | None) -> None:
                if not confirmed:
                    return
                self._autosave_tick()
                if node.node_type == "folder":
                    self.binder.remove_node(node.id, promote_children=True)
                    self._rebuild_binder_tree()
                    self._set_message(f"Removed folder '{node.title}' (children preserved).")
                    return
                if node.path:
                    full = self.workspace.base_dir / node.path
                    try:
                        archived = self.workspace.trash_note(full, in_draft_binder=True)
                    except (ValueError, FileNotFoundError) as exc:
                        self._set_message(f"Trash failed: {exc}")
                        return
                    self.binder.remove_node(node.id)
                    self._reload_if_open(full)
                    self._rebuild_binder_tree()
                    if self.query_one("#main-editor", RocinEditor).file_path is None:
                        self._open_initial_document()
                    self._refresh_chrome()
                    self._set_message(f"Archived to .trash/{archived.name} (Ctrl-K T to restore)")

            self.push_screen(ConfirmModal("Trash / Remove Binder Item", msg), on_confirm)
            return

        if ref_path is not None and ref_path.resolve() != self.workspace.scratchpad.resolve():
            ref_note = self.workspace.load_note(ref_path)
            title = ref_note.title
            bl_count = count_backlinks(self.workspace, ref_note) if ref_path.exists() else 0
            backlink_warn = (
                f"\nWarning: {bl_count} note(s) currently link to '{title}'."
                if bl_count > 0
                else ""
            )

            def on_confirm_ref(confirmed: bool | None) -> None:
                if not confirmed:
                    return
                self._autosave_tick()
                try:
                    archived = self.workspace.trash_note(ref_path, in_draft_binder=False)
                except (ValueError, FileNotFoundError) as exc:
                    self._set_message(f"Trash failed: {exc}")
                    return
                self._reload_if_open(ref_path)
                self._rebuild_binder_tree()
                if self.query_one("#main-editor", RocinEditor).file_path is None:
                    self._open_initial_document()
                self._refresh_chrome()
                self._set_message(f"Archived to .trash/{archived.name} (Ctrl-K T to restore)")

            self.push_screen(
                ConfirmModal(
                    "Trash Reference Note",
                    f"Move '{title}' to .trash/ inside this project?{backlink_warn}\n"
                    "(Recoverable anytime via Ctrl-K T or scribe trash.)",
                ),
                on_confirm_ref,
            )
            return

        self._set_message("Highlight a note or folder in the Binder first to trash/remove it.")

    def cmd_trash_dialog(self) -> None:
        def on_done(result: tuple[str, str] | None) -> None:
            if not result:
                return
            action, name = result
            if action == "restore":
                try:
                    restored = self.workspace.restore_trashed_note(name, binder=self.binder)
                except (ValueError, FileNotFoundError, OSError) as exc:
                    self._set_message(f"Restore failed: {exc}")
                    return
                self._rebuild_binder_tree()
                self._open_in_main(restored)
                self._refresh_chrome()
                self._set_message(f"Restored {restored.relative_to(self.workspace.base_dir)}")
            elif action == "delete":
                try:
                    self.workspace.delete_trashed_note(name)
                except (ValueError, FileNotFoundError, OSError) as exc:
                    self._set_message(f"Delete failed: {exc}")
                    return
                self._rebuild_binder_tree()
                self._refresh_chrome()
                self._set_message(f"Permanently deleted {name} from Trash.")
            elif action == "empty":
                removed, _ = self.workspace.empty_trash()
                self._rebuild_binder_tree()
                self._refresh_chrome()
                self._set_message(f"Emptied Trash ({removed} archived note(s) deleted).")

        self.push_screen(TrashModal(self.workspace), on_done)

    def cmd_move_up(self) -> None:
        node_id = self._selected_binder_node_id
        if node_id and self.binder.move_node(node_id, "up"):
            self._rebuild_binder_tree(select_node_id=node_id)
            self._set_message("Moved Binder item up.")
        else:
            self._set_message("Highlight a Draft Binder item to reorder (Ctrl-K U / Ctrl-K J).")

    def cmd_move_down(self) -> None:
        node_id = self._selected_binder_node_id
        if node_id and self.binder.move_node(node_id, "down"):
            self._rebuild_binder_tree(select_node_id=node_id)
            self._set_message("Moved Binder item down.")
        else:
            self._set_message("Highlight a Draft Binder item to reorder (Ctrl-K U / Ctrl-K J).")

    def cmd_create_snapshot(self) -> None:
        ed = self._active_editor()
        if ed.file_path is None:
            self._set_message("No active file to snapshot.")
            return
        self._save_editor(ed)

        def on_done(label: str | None) -> None:
            if label is None:
                return
            assert ed.file_path is not None
            snap = create_snapshot(self.workspace, ed.file_path, label=label)
            self._set_message(f"Snapshot saved: {snap.path.name}")

        self.push_screen(
            PromptModal(
                "Snapshot Scene",
                placeholder="e.g. before-rewrite",
                field_label="Snapshot label (optional)",
            ),
            on_done,
        )

    def cmd_snapshot_history(self) -> None:
        ed = self._active_editor()
        if ed.file_path is None:
            self._set_message("No active file.")
            return
        self._save_editor(ed)

        def on_done(msg: str | None) -> None:
            if msg and ed.file_path is not None:
                ed.load_file(ed.file_path, show_frontmatter=ed.show_frontmatter)
                self._refresh_chrome()
                self._set_message(msg)

        self.push_screen(SnapshotModal(self.workspace, ed.file_path), on_done)

    def cmd_properties_dialog(self) -> None:
        ed = self._active_editor()
        if ed.file_path is None or not ed.file_path.exists():
            self._set_message("No active file for YAML properties.")
            return
        self._save_editor(ed, force=False)
        note = self.workspace.load_note(ed.file_path)

        def on_done(changed: bool | None) -> None:
            if changed and ed.file_path is not None:
                ed.load_file(ed.file_path, show_frontmatter=ed.show_frontmatter)
                self._refresh_active_schema()
                self._rebuild_binder_tree()
                self._refresh_chrome()
                self._set_message(f"Updated YAML properties on {ed.file_path.name}")

        self.push_screen(PropertiesModal(self.workspace, note), on_done)

    def cmd_links_dialog(self) -> None:
        ed = self._active_editor()
        if ed.file_path is None or not ed.file_path.exists():
            self._set_message("No active file for Links & Backlinks.")
            return
        self._save_editor(ed, force=False)
        note = self.workspace.load_note(ed.file_path)

        def on_done(result: dict[str, Any] | None) -> None:
            if not result:
                return
            action = result.get("action")
            target_path = result.get("path")
            if action == "open_main" and isinstance(target_path, Path):
                self._open_in_main(target_path)
                self.query_one("#main-editor", RocinEditor).focus()
                self._set_message(f"Opened {target_path.name} from Links")
            elif action == "open_reference" and isinstance(target_path, Path):
                self._open_in_reference(target_path)
                self._set_message(f"Opened {target_path.name} in Reference Split")
            elif action == "create_main" and isinstance(result.get("title"), str):
                self.cmd_new_note(initial_title=result["title"], open_in_reference=False)
            elif action == "create_reference" and isinstance(result.get("title"), str):
                self.cmd_new_note(initial_title=result["title"], open_in_reference=True)

        self.push_screen(LinksModal(self.workspace, note), on_done)

    def cmd_follow_link(self) -> None:
        ed = self._active_editor()
        if ed.file_path is None:
            self._set_message("No active file.")
            return
        row, col = ed.cursor_location
        target = wikilink_at_cursor(ed.text, row, col)
        if not target:
            self.cmd_links_dialog()
            return
        found = resolve_wikilink(self.workspace, target)
        ref_ed = self.query_one("#reference-editor", RocinEditor)
        if found is None:
            # Offer instant creation pre-filled with the [[Link]] title (opens in Ref Split if following from Papyrus)
            self.cmd_new_note(initial_title=target, open_in_reference=(ed is not ref_ed))
            return
        if ed is ref_ed:
            self._open_in_main(found.path)
            self.query_one("#main-editor", RocinEditor).focus()
            self._set_message(f"Followed [[{target}]] -> {found.title}")
        else:
            self._open_in_reference(found.path)
            self._set_message(f"Followed [[{target}]] -> Reference Split ({found.title})")

    def cmd_compile_dialog(self) -> None:
        self._autosave_tick()

        def on_done(result: dict[str, Any] | str | None) -> None:
            if not result:
                return
            if isinstance(result, dict):
                path = result.get("path")
                if isinstance(path, Path):
                    self._last_compiled_path = path
                msg = str(result.get("message") or "")
                if msg:
                    self._set_message(msg)
            else:
                self._set_message(str(result))

        self.push_screen(CompileModal(self.workspace), on_done)

    def _should_show_welcome(self) -> bool:
        if self._explicit_project:
            return False
        if self.config.get("onboarded", False):
            return False
        if self.workspace.is_external or self.workspace.project is not None:
            return False
        if list_projects(self.workspace.root_dir) or list_linked_projects(self.workspace.root_dir):
            return False
        if self.workspace.iter_notes():
            return False
        return True

    def _switch_to_project(
        self,
        proj: str | None = None,
        message: str | None = None,
        base_dir: Path | None = None,
        root_dir: Path | None = None,
    ) -> None:
        effective_root = root_dir if root_dir is not None else self.workspace.root_dir
        self.workspace = get_workspace(project=proj, root_dir=effective_root, base_dir=base_dir)
        self.workspace.init()
        self.binder = Binder(self.workspace)
        self._save_preferences()
        self._rebuild_binder_tree()
        self._open_initial_document()
        self._refresh_chrome()
        self.query_one("#main-editor", RocinEditor).focus()
        self._set_message(message or f"Switched workspace to '{self.workspace.name}'")

    def _open_or_init_external_folder(self, raw_path: str | None = None) -> None:
        def handle_path(chosen: str | None) -> None:
            if not chosen or not chosen.strip():
                self.query_one("#main-editor", RocinEditor).focus()
                return
            candidate = Path(chosen.strip()).expanduser()
            if candidate.is_symlink():
                self._set_message(f"Refusing to open symlinked folder: {candidate}")
                return
            if candidate.exists() and not candidate.is_dir():
                self._set_message(f"Not a directory: {candidate}")
                return
            try:
                resolved = candidate.resolve()
            except OSError as exc:
                self._set_message(f"Invalid path: {exc}")
                return

            if resolved.is_dir() and is_rocin_project_dir(resolved):
                try:
                    link_external_project(resolved, root_dir=self.workspace.root_dir)
                except (ValueError, OSError) as exc:
                    self._set_message(f"Could not link folder: {exc}")
                    return
                self.config["onboarded"] = True
                self._switch_to_project(
                    base_dir=resolved,
                    message=f"Opened folder '{resolved.name}' ({resolved})",
                )
                return

            def finish_init(add_gitignore: bool) -> None:
                try:
                    ws, added = init_external_project(
                        resolved,
                        root_dir=self.workspace.root_dir,
                        add_gitignore=add_gitignore,
                    )
                except (ValueError, OSError) as exc:
                    self._set_message(f"Could not initialize folder: {exc}")
                    return
                self.config["onboarded"] = True
                extra = f" · updated .gitignore ({', '.join(added)})" if added else ""
                self._switch_to_project(
                    base_dir=ws.base_dir,
                    message=f"Initialized '{ws.name}' at {ws.base_dir}{extra}",
                )

            def on_confirm_init(confirmed: bool | None) -> None:
                if not confirmed:
                    self.query_one("#main-editor", RocinEditor).focus()
                    self._set_message("Folder initialization cancelled.")
                    return
                if (resolved / ".git").exists():
                    self.push_screen(
                        ConfirmModal(
                            "Git Repository Detected",
                            (
                                f"'{resolved.name}' is a Git repository.\n\n"
                                "Add Rocin's generated folders (exports/ and .trash/) to .gitignore?\n"
                                "Your prose, YAML frontmatter, and binder.yaml stay tracked in Git."
                            ),
                        ),
                        lambda ans: finish_init(bool(ans)),
                    )
                else:
                    finish_init(False)

            self.push_screen(
                ConfirmModal(
                    "Initialize Rocin Project?",
                    (
                        f"'{resolved}' does not have a binder.yaml yet.\n\n"
                        "Initialize it as a Rocin project (adds draft/, characters/, timelines/, "
                        "binder.yaml, and scratchpad.md)?"
                    ),
                ),
                on_confirm_init,
            )

        if raw_path is not None:
            handle_path(raw_path)
            return
        self.push_screen(
            PromptModal(
                "Open Folder / Git Repo",
                placeholder="e.g. ~/repos/my-novel or .",
                field_label="Directory path (local folder or cloned Git repository)",
            ),
            handle_path,
        )

    def _open_storage_modal(self) -> None:
        def apply_mode(mode: str, custom_path: str | None = None) -> None:
            try:
                new_root = set_storage_root(mode, custom_path=custom_path)
            except ValueError as exc:
                self._set_message(f"Storage update failed: {exc}")
                return
            self.config = load_config(new_root)
            self._switch_to_project(
                proj=None,
                root_dir=new_root,
                message=f"Default storage set to {describe_storage_root(new_root)}",
            )

        def on_pick(mode: str | None) -> None:
            if not mode:
                return
            if mode == "custom":
                self.push_screen(
                    PromptModal(
                        "Custom Default Storage Folder",
                        placeholder="e.g. ~/Writing/Rocin",
                        field_label="Folder where new managed projects & config live",
                    ),
                    lambda raw: apply_mode("custom", raw.strip()) if raw and raw.strip() else None,
                )
                return
            apply_mode(mode)

        self.push_screen(StorageModal(), on_pick)

    def _open_welcome_modal(self) -> None:
        def on_choice(choice: str | None) -> None:
            self.config["onboarded"] = True
            if choice == "demo":
                ws, _ = create_demo_project(root_dir=self.workspace.root_dir)
                self._switch_to_project(
                    ws.project,
                    message="Opened Don Quixote example project ('la-mancha') · Ctrl-K P starts your own project",
                )
                return
            if choice == "new_project":
                def on_name(name: str | None) -> None:
                    if not name or not name.strip():
                        self._save_preferences()
                        self.query_one("#main-editor", RocinEditor).focus()
                        self._set_message("Ready. Press Ctrl-K P to create a project or Ctrl-K N for a new note.")
                        return
                    try:
                        ws = create_project(name.strip(), root_dir=self.workspace.root_dir)
                    except (ValueError, FileExistsError) as exc:
                        self._save_preferences()
                        self._set_message(f"Could not create project: {exc} (press Ctrl-K P to retry)")
                        return
                    self._switch_to_project(
                        ws.project,
                        message=f"Created project '{ws.project}' · Press Ctrl-K N to create your first scene",
                    )

                self.push_screen(
                    PromptModal(
                        "Create New Project",
                        placeholder="e.g. my-novel",
                        field_label="Project slug (lowercase letters, digits, hyphens)",
                    ),
                    on_name,
                )
                return
            if choice == "open_folder":
                self._open_or_init_external_folder()
                return
            self._save_preferences()
            self.query_one("#main-editor", RocinEditor).focus()
            self._set_message("Ready. Press Ctrl-K N for a new note, Ctrl-K P for projects, or Ctrl-J for help.")

        self.push_screen(WelcomeModal(), on_choice)

    def cmd_project_dialog(self) -> None:
        self._autosave_tick()

        def on_done(result: Any) -> None:
            if not result:
                return
            if isinstance(result, str):
                proj = None if result == "global" else result
                self._switch_to_project(proj)
                return
            if isinstance(result, dict):
                action = result.get("action")
                if action == "switch_managed":
                    self._switch_to_project(result.get("project"))
                elif action == "open_folder":
                    self._open_or_init_external_folder(result.get("path"))
                elif action == "storage":
                    self._open_storage_modal()

        self.push_screen(
            ProjectModal(
                self.workspace.project if not self.workspace.is_external else None,
                active_external_dir=self.workspace.external_path,
                root_dir=self.workspace.root_dir,
            ),
            on_done,
        )

    def cmd_focus_binder(self) -> None:
        if not self.show_binder:
            self.show_binder = True
            self.zen_mode = False
            self._apply_layout_visibility()
            self._save_preferences()
            self._refresh_chrome()
        tree = self.query_one("#binder-tree", RocinTree)
        tree.focus()
        if tree.cursor_line < 0:
            tree.action_cursor_down()
        self._set_message("Binder focused (↑/↓ move · Space expand · Enter open · Esc editor)")

    def cmd_focus_editor(self) -> None:
        self.query_one("#main-editor", RocinEditor).focus()
        self._set_message("Editor focused.")

    def cmd_focus_reference(self) -> None:
        if not self.show_reference:
            self.show_reference = True
            self.zen_mode = False
            ref = self.query_one("#reference-editor", RocinEditor)
            if ref.file_path is None and (
                self.workspace.scratchpad.exists()
                or materialize_icloud_file(self.workspace.scratchpad, timeout=2.0)
            ):
                ref.load_file(self.workspace.scratchpad, show_frontmatter=False)
            self._apply_layout_visibility()
            self._save_preferences()
            self._refresh_chrome()
        self.query_one("#reference-editor", RocinEditor).focus()
        self._set_message("Reference pane focused (Ctrl-Q K open note · Esc editor)")

    def _open_dataview_modal(
        self,
        context_note: Any = None,
        note_blocks: list[LedgerBlock] | None = None,
    ) -> None:
        def on_done(result: dict[str, Any] | None) -> None:
            if not result:
                return
            edited_paths: list[Path] = result.get("edited") or []
            for p in edited_paths:
                self._reload_if_open(p)
            if edited_paths:
                self._rebuild_binder_tree()
                self._refresh_chrome()

            action = result.get("action")
            target_path = result.get("path")
            if action == "open_main" and isinstance(target_path, Path):
                self._open_in_main(target_path)
                self.query_one("#main-editor", RocinEditor).focus()
                self._set_message(f"Opened {target_path.name} from Ledger")
            elif action == "open_reference" and isinstance(target_path, Path):
                self._open_in_reference(target_path)
                self._set_message(f"Opened {target_path.name} in Reference Split")

        self.push_screen(
            LedgerModal(self.workspace, context_note=context_note, note_blocks=note_blocks),
            on_done,
        )

    def cmd_dataview_dialog(self) -> None:
        self._autosave_tick()
        main_ed = self.query_one("#main-editor", RocinEditor)
        context_note = None
        note_blocks: list[LedgerBlock] = []
        if main_ed.file_path is not None and main_ed.file_path.exists():
            context_note = self.workspace.load_note(main_ed.file_path)
            note_blocks = extract_ledger_blocks_with_titles(context_note.content)
        self._open_dataview_modal(context_note=context_note, note_blocks=note_blocks)

    def cmd_find_in_scene(self) -> None:
        ed = self._active_editor()

        def on_done(term: str | None) -> None:
            if not term:
                return
            self.last_search = term
            if ed.find_next(term):
                self._set_message(f"Found '{term}' (Ctrl-L for next)")
            else:
                self._set_message(f"No match for '{term}'")

        self.push_screen(
            PromptModal(
                "Find in Scene",
                placeholder="Search text",
                initial=self.last_search,
                field_label="Find text in current document",
            ),
            on_done,
        )

    def cmd_find_next(self) -> None:
        if not self.last_search:
            self.cmd_find_in_scene()
            return
        ed = self._active_editor()
        if ed.find_next(self.last_search):
            self._set_message(f"Next match for '{self.last_search}'")
        else:
            self._set_message(f"No match for '{self.last_search}'")

    def cmd_quick_open(self) -> None:
        notes = self.workspace.iter_notes()

        def on_done(path: Path | None) -> None:
            if path is not None:
                self._open_in_main(path)
                self.query_one("#main-editor", RocinEditor).focus()
                self._set_message(f"Opened {path.name}")

        self.push_screen(QuickOpenModal(notes, title="Quick Open / YAML Filter"), on_done)

    def cmd_open_in_reference(self) -> None:
        notes = self.workspace.iter_notes()

        def on_done(path: Path | None) -> None:
            if path is not None:
                self._open_in_reference(path)
                self._set_message(f"Opened {path.name} in Reference Split")

        self.push_screen(QuickOpenModal(notes, title="Open in Reference Split"), on_done)

    def cmd_jump_top(self) -> None:
        self._active_editor().jump_top()
        self._refresh_chrome()

    def cmd_jump_bottom(self) -> None:
        self._active_editor().jump_bottom()
        self._refresh_chrome()

    def cmd_quick_scratch(self) -> None:
        def on_done(text: str | None) -> None:
            if not text:
                return
            scratch_resolved = self.workspace.scratchpad.resolve()
            editors = [
                self.query_one("#main-editor", RocinEditor),
                self.query_one("#reference-editor", RocinEditor),
            ]
            for ed in editors:
                if ed.file_path and ed.file_path.resolve() == scratch_resolved and ed.dirty:
                    if not self._save_editor(ed, force=False):
                        return
            try:
                self.workspace.append_quick(text)
            except (RuntimeError, ValueError, OSError) as exc:
                self._set_message(f"Quick capture failed: {exc}")
                return
            for ed in editors:
                if ed.file_path and ed.file_path.resolve() == scratch_resolved:
                    ed.reload_preserving_cursor()
            self._refresh_chrome()
            self._set_message("Logged quick note to scratchpad.md")

        self.push_screen(
            PromptModal(
                "Quick Capture to Scratchpad",
                placeholder="Jot a fleeting idea...",
                field_label="Note text (appended to scratchpad.md)",
            ),
            on_done,
        )

    def cmd_papyrus_deck(self, window_index: int = 0) -> None:
        ed = self._active_editor()
        if ed.file_path is None or not ed.file_path.exists():
            self._set_message("No active file for Papyrus Deck.")
            return
        self._save_editor(ed, force=False)
        note = self.workspace.load_note(ed.file_path)

        def on_done(outcome: ActionOutcome | None) -> None:
            if outcome is None:
                return
            if outcome.meta_changed and ed.file_path is not None:
                ed.load_file(ed.file_path, show_frontmatter=ed.show_frontmatter)
                self._refresh_active_schema()
                self._rebuild_binder_tree()
                self._refresh_chrome()
            if outcome.customize_window and ed.file_path is not None:
                fresh_note = self.workspace.load_note(ed.file_path)

                def on_built(saved: bool | None) -> None:
                    if saved and ed.file_path is not None:
                        ed.load_file(ed.file_path, show_frontmatter=ed.show_frontmatter)
                        self._refresh_active_schema()
                        self._refresh_chrome()
                        self._set_message(f"Saved custom Papyrus window to {ed.file_path.name}")
                    self.cmd_papyrus_deck(window_index=outcome.window_index)

                self.push_screen(
                    PapyrusWindowBuilderModal(self.workspace, fresh_note, window_index=outcome.window_index),
                    on_built,
                )
                return
            if outcome.insert_text:
                ed.insert(outcome.insert_text)
                ed.focus()
            if outcome.open_reference is not None:
                self._open_in_reference(outcome.open_reference)
            if outcome.open_main is not None:
                self._open_in_main(outcome.open_main)
                self.query_one("#main-editor", RocinEditor).focus()
            for mode in outcome.toggle_modes:
                if mode == "zen":
                    self.cmd_toggle_zen()
                elif mode == "binder":
                    self.cmd_toggle_binder()
                elif mode == "reference":
                    self.cmd_toggle_reference()
                elif mode == "frontmatter":
                    self.cmd_toggle_frontmatter()
                elif mode == "typewriter":
                    self.cmd_toggle_typewriter()
                elif mode == "theme":
                    self.cmd_cycle_theme()
            if outcome.run_query:
                self._open_dataview_modal(
                    context_note=note,
                    note_blocks=[LedgerBlock(title="Deck Query", query=outcome.run_query)],
                )
            if outcome.message:
                self._set_message(outcome.message)

        self.push_screen(PapyrusDeckModal(self.workspace, note, window_index=window_index), on_done)

    def cmd_toggle_binder(self) -> None:
        self.show_binder = not self.show_binder
        self.zen_mode = False
        self._apply_layout_visibility()
        self._save_preferences()
        self._refresh_chrome()
        if self.show_binder:
            tree = self.query_one("#binder-tree", RocinTree)
            tree.focus()
            if tree.cursor_line < 0:
                tree.action_cursor_down()
            self._set_message("Binder opened & focused (↑/↓ move · Enter open · Esc editor)")
        else:
            self.query_one("#main-editor", RocinEditor).focus()
            self._set_message("Binder hidden.")

    def cmd_toggle_reference(self) -> None:
        self.show_reference = not self.show_reference
        self.zen_mode = False
        ref = self.query_one("#reference-editor", RocinEditor)
        if self.show_reference and ref.file_path is None:
            if self._ensure_local_file(self.workspace.scratchpad) and self.workspace.scratchpad.exists():
                ref.load_file(self.workspace.scratchpad, show_frontmatter=False)
        self._apply_layout_visibility()
        self._save_preferences()
        self._refresh_chrome()
        if self.show_reference:
            ref.focus()
            self._set_message("Reference pane opened & focused (Ctrl-Q K open note · Esc editor)")
        else:
            self.query_one("#main-editor", RocinEditor).focus()
            self._set_message("Reference pane hidden.")

    def cmd_toggle_frontmatter(self) -> None:
        self.show_frontmatter = not self.show_frontmatter
        ed = self.query_one("#main-editor", RocinEditor)
        ed.set_frontmatter_visible(self.show_frontmatter)
        self._save_preferences()
        self._refresh_chrome()
        mode = "Raw YAML visible" if self.show_frontmatter else "Clean Prose View"
        self._set_message(f"Frontmatter mode: {mode}")

    def cmd_toggle_typewriter(self) -> None:
        self.typewriter_scroll = not self.typewriter_scroll
        self._apply_layout_visibility()
        self._save_preferences()
        self._refresh_chrome()
        self._set_message(f"Typewriter scroll: {'ON' if self.typewriter_scroll else 'OFF'}")

    def cmd_cycle_theme(self) -> None:
        self.active_theme = next_theme(self.active_theme)
        self._apply_theme()
        self._save_preferences()
        self._set_message(f"Theme: {THEME_LABELS[self.active_theme]}")

    def cmd_toggle_papyrus_hud(self) -> None:
        self.show_papyrus_hud = not self.show_papyrus_hud
        if self.show_papyrus_hud:
            self.zen_mode = False
            self._refresh_active_schema()
        self._apply_layout_visibility()
        self._save_preferences()
        self._refresh_chrome()
        self._set_message(f"Papyrus YAML Strip: {'ON' if self.show_papyrus_hud else 'OFF'}")

    def cmd_toggle_zen(self) -> None:
        if not self.zen_mode:
            self._pre_zen_state = (
                self.show_binder,
                self.show_reference,
                self.help_level,
                self.show_papyrus_hud,
            )
            self.show_binder = False
            self.show_reference = False
            self.help_level = 0
            self.show_papyrus_hud = False
            self.zen_mode = True
            self._set_message("Zen Mode ON (Ctrl-O Z to restore)")
        else:
            (
                self.show_binder,
                self.show_reference,
                self.help_level,
                self.show_papyrus_hud,
            ) = self._pre_zen_state
            self.zen_mode = False
            self._set_message("Zen Mode OFF")
        self._apply_layout_visibility()
        self._refresh_chrome()

    def cmd_format_bold(self) -> None:
        self._active_editor().wrap_selection("**", "**")

    def cmd_format_italic(self) -> None:
        self._active_editor().wrap_selection("*", "*")

    def cmd_format_heading(self) -> None:
        self._active_editor().cycle_heading()

    def cmd_format_quote(self) -> None:
        self._active_editor().toggle_blockquote()

    def cmd_format_scene_break(self) -> None:
        self._active_editor().insert_scene_break()


def _disable_ixon() -> list[Any] | None:
    """Disable terminal XON/XOFF flow control so Ctrl-Q and Ctrl-S reach Rocin."""
    if not sys.stdin.isatty():
        return None
    try:
        fd = sys.stdin.fileno()
        old_attrs = termios.tcgetattr(fd)
        new_attrs = list(old_attrs)
        new_attrs[0] = new_attrs[0] & ~termios.IXON
        termios.tcsetattr(fd, termios.TCSANOW, new_attrs)
        return old_attrs
    except (OSError, termios.error, ValueError):
        return None


def _restore_termios(old_attrs: list[Any] | None) -> None:
    if old_attrs is None or not sys.stdin.isatty():
        return
    try:
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, old_attrs)
    except (OSError, termios.error, ValueError):
        pass


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="rocin",
        description="Rocin: WordStar-inspired terminal word processor with Scrivener Binder.",
    )
    parser.add_argument("--version", action="version", version=f"rocin {__version__}")
    parser.add_argument(
        "project",
        nargs="?",
        help="Project name, folder/Git repo path (e.g. '.' or '~/repos/my-novel'), or 'global'",
    )
    parser.add_argument(
        "-p",
        "--project",
        dest="project_flag",
        metavar="NAME_OR_PATH",
        help="Project name or folder path to open (same as positional argument)",
    )
    parser.add_argument("--new-project", metavar="NAME", help="Create and open a new managed project")
    parser.add_argument(
        "--init",
        action="store_true",
        help="Initialize the target folder (or current directory) as a standalone Rocin project",
    )
    parser.add_argument(
        "--gitignore",
        action="store_true",
        help="When used with --init inside a Git repo, add exports/ and .trash/ to .gitignore",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Create (if needed) and open the built-in Don Quixote ('la-mancha') demo project",
    )
    parser.add_argument("--theme", choices=THEME_ORDER, help="Override startup color theme")
    args = parser.parse_args(argv)

    project = args.project_flag or args.project
    base_dir: Path | None = None
    pending_init_dir: Path | None = None

    if args.demo:
        ws, _ = create_demo_project()
        project = ws.project
    elif args.new_project:
        try:
            ws = create_project(args.new_project)
            project = ws.project
        except (ValueError, FileExistsError) as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
    elif args.init:
        target = Path(project or ".").expanduser()
        try:
            ws, _ = init_external_project(target, add_gitignore=args.gitignore)
            base_dir = ws.base_dir
            project = None
        except (ValueError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
    elif project and looks_like_path(project):
        target = Path(project).expanduser()
        if target.is_symlink():
            print(f"Refusing to open symlinked directory: {target}", file=sys.stderr)
            sys.exit(1)
        if target.exists() and not target.is_dir():
            print(f"Not a directory: {target}", file=sys.stderr)
            sys.exit(1)
        if target.is_dir() and is_rocin_project_dir(target):
            resolved = target.resolve()
            link_external_project(resolved)
            base_dir = resolved
            project = None
        else:
            pending_init_dir = target
            project = None

    old_attrs = _disable_ixon()
    try:
        app = RocinApp(
            project=project,
            theme_override=args.theme,
            base_dir=base_dir,
            pending_init_dir=pending_init_dir,
        )
        app.run()
    finally:
        _restore_termios(old_attrs)


if __name__ == "__main__":
    main()
