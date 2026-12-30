"""Rocin TUI application: WordStar 4.0 keyboard focus + Scrivener Binder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.timer import Timer
from textual.widgets import Markdown, Static, Tree
from textual.widgets.tree import TreeNode

from rocin.core import (
    Binder,
    BinderNode,
    NoteSchema,
    count_backlinks,
    detect_cwd_project,
    format_papyrus_hud_fields,
    get_workspace,
    is_icloud_evicted,
    list_projects,
    load_config,
    looks_like_path,
    render_preview_markdown,
    resolve_schema_for_note,
    save_config,
)
from rocin.tui.chords import CHORD_ACTION_MAP, CHORD_PREFIXES, render_help_ribbon
from rocin.tui.controllers import (
    BinderCommandsMixin,
    DocumentControllerMixin,
    ProjectControllerMixin,
    ViewCommandsMixin,
)
from rocin.tui.editor import RocinEditor
from rocin.tui.launcher import _disable_ixon, _restore_termios, main
from rocin.tui.modals import open_exported_file
from rocin.tui.themes import (
    ROCIN_CSS,
    THEME_ORDER,
    ThemePalette,
    discover_theme_palettes,
    render_theme_css,
    resolve_theme_name,
)


class RocinTree(Tree[Any]):
    """Binder tree that yields WordStar chord keys to RocinApp before handling them."""

    async def _on_key(self, event: events.Key) -> None:
        interceptor = getattr(self.app, "intercept_chord_key", None)
        if interceptor is not None and interceptor(event):
            return
        await super()._on_key(event)


class RocinApp(
    DocumentControllerMixin,
    ProjectControllerMixin,
    BinderCommandsMixin,
    ViewCommandsMixin,
    App[None],
):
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

        self._theme_order, self._theme_palettes, self._theme_labels = discover_theme_palettes(
            self.workspace
        )
        self._registered_custom_themes: dict[str, ThemePalette] = {}
        self.active_theme: str = resolve_theme_name(
            theme_override or str(self.config.get("theme") or THEME_ORDER[0]),
            available=self._theme_order,
        )
        try:
            self.help_level: int = max(0, min(2, int(self.config.get("help_level", 1))))
        except (TypeError, ValueError):
            self.help_level = 1
        self.show_binder: bool = bool(self.config.get("show_binder", True))
        self.show_reference: bool = bool(self.config.get("show_reference", False))
        self.show_preview: bool = False
        self.show_frontmatter: bool = bool(self.config.get("show_frontmatter", False))
        self.show_papyrus_hud: bool = bool(self.config.get("show_papyrus_hud", True))
        self.typewriter_scroll: bool = bool(self.config.get("typewriter_scroll", False))
        self.zen_mode: bool = False
        self._pre_zen_state: tuple[bool, bool, bool, int, bool] = (True, False, False, 1, True)

        self.pending_prefix: str | None = None
        self._last_chord_event: events.Key | None = None
        self.last_search: str = ""
        self._selected_binder_node_id: str | None = None
        self._selected_binder_path: Path | None = None
        self._is_scratchpad_active: bool = True
        self._other_draft_words: int = 0
        self._main_in_draft: bool = False
        self._session_start_words: int | None = None
        try:
            self._session_word_goal: int = max(0, int(self.config.get("session_word_goal") or 0))
        except (TypeError, ValueError):
            self._session_word_goal = 0
        self._preview_timer: Timer | None = None
        self._active_schema: NoteSchema | None = None
        self._active_backlink_count: int = 0
        self._last_compiled_path: Path | None = None
        self._cached_is_git_repo: bool = False
        self._cached_scratchpad_resolved: Path | None = None
        self._refresh_workspace_caches()

    def _refresh_workspace_caches(self) -> None:
        self._cached_is_git_repo = bool(self.workspace.is_external and self.workspace.is_git_repo)
        try:
            self._cached_scratchpad_resolved = self.workspace.scratchpad.resolve()
        except OSError:
            self._cached_scratchpad_resolved = None

    def _update_scratchpad_cache(self, path: Path | None) -> None:
        if path is None:
            self._is_scratchpad_active = True
            return
        if self._cached_scratchpad_resolved is None:
            self._is_scratchpad_active = False
            return
        try:
            self._is_scratchpad_active = path.resolve() == self._cached_scratchpad_resolved
        except OSError:
            self._is_scratchpad_active = False

    def _stop_preview_timer(self) -> None:
        if self._preview_timer is not None:
            self._preview_timer.stop()
            self._preview_timer = None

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
            with Vertical(id="preview-pane", classes="hidden"):
                yield Static(
                    "LIVE PREVIEW (read-only · Ctrl-O M to close)",
                    id="preview-header",
                    markup=False,
                )
                with VerticalScroll(id="preview-scroll"):
                    yield Markdown("", id="preview-markdown")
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
        self._capture_session_baseline()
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

    def on_unmount(self) -> None:
        self._stop_preview_timer()

    # --- State & Visual Refresh ---
    def _save_preferences(self) -> None:
        latest = load_config(self.workspace.root_dir)
        if self.config.get("onboarded"):
            latest["onboarded"] = True
        if self.workspace.is_external and self.workspace.external_path is not None:
            latest["active_project"] = None
            latest["active_external_dir"] = str(self.workspace.external_path)
        else:
            latest["active_project"] = self.workspace.project
            latest["active_external_dir"] = None
        latest["theme"] = self.active_theme
        if self.zen_mode:
            pre_binder, pre_ref, _, pre_help, pre_hud = self._pre_zen_state
            latest["help_level"] = pre_help
            latest["show_binder"] = pre_binder
            latest["show_reference"] = pre_ref
            latest["show_papyrus_hud"] = pre_hud
        else:
            latest["help_level"] = self.help_level
            latest["show_binder"] = self.show_binder
            latest["show_reference"] = self.show_reference
            latest["show_papyrus_hud"] = self.show_papyrus_hud
        latest["show_frontmatter"] = self.show_frontmatter
        latest["typewriter_scroll"] = self.typewriter_scroll
        self.config = latest
        save_config(self.config, root_dir=self.workspace.root_dir)

    def _refresh_theme_registry(self) -> None:
        self._theme_order, self._theme_palettes, self._theme_labels = discover_theme_palettes(
            self.workspace
        )
        self.active_theme = resolve_theme_name(self.active_theme, available=self._theme_order)

    def _apply_theme(self) -> None:
        palette = self._theme_palettes.get(self.active_theme)
        if (
            palette is not None
            and self.active_theme not in THEME_ORDER
            and self._registered_custom_themes.get(self.active_theme) != palette
        ):
            self.stylesheet.add_source(
                render_theme_css(palette),
                read_from=("rocin-custom-theme", self.active_theme),
            )
            self.stylesheet.parse()
            self.stylesheet.update(self)
            self._registered_custom_themes[self.active_theme] = palette
        known_names = set(THEME_ORDER) | set(self._theme_order) | set(self._registered_custom_themes)
        for name in known_names:
            self.screen.remove_class(f"theme-{name}")
        self.screen.add_class(f"theme-{self.active_theme}")
        self.query_one("#main-editor", RocinEditor).apply_rocin_theme(self.active_theme, palette=palette)
        self.query_one("#reference-editor", RocinEditor).apply_rocin_theme(self.active_theme, palette=palette)

    def _is_scratchpad_open(self) -> bool:
        return self._is_scratchpad_active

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
        preview_pane = self.query_one("#preview-pane")
        help_bar = self.query_one("#help-bar", Static)
        hud = self.query_one("#papyrus-hud")

        binder_pane.set_class(not self.show_binder, "hidden")
        ref_pane.set_class(not self.show_reference or self.show_preview, "hidden")
        preview_pane.set_class(not self.show_preview, "hidden")
        hide_help = (self.help_level <= 0) and (self.pending_prefix is None)
        help_bar.set_class(hide_help, "hidden")
        hide_hud = (not self.show_papyrus_hud) or self.zen_mode or self._is_scratchpad_open()
        hud.set_class(hide_hud, "hidden")

        editor = self.query_one("#main-editor", RocinEditor)
        editor.typewriter_scroll = self.typewriter_scroll

    def _capture_session_baseline(self) -> None:
        editor = self.query_one("#main-editor", RocinEditor)
        scene_words = editor.word_count
        self._session_start_words = (
            self._other_draft_words + scene_words if self._main_in_draft else self._other_draft_words
        )

    def _refresh_preview_pane(self) -> None:
        if not self.show_preview or not self.is_mounted:
            return
        try:
            editor = self.query_one("#main-editor", RocinEditor)
        except NoMatches:
            return
        context_note = None
        if editor.file_path is not None and editor.file_path.exists():
            try:
                context_note = self.workspace.load_note(editor.file_path)
            except (OSError, ValueError):
                context_note = None
        rendered = render_preview_markdown(
            self.workspace,
            editor.serialize_full_text(),
            context_note=context_note,
        )
        try:
            self.query_one("#preview-header", Static).update(
                f"PREVIEW ▸ {editor.doc_title} (read-only · Ctrl-O M close)"
            )
            self.query_one("#preview-markdown", Markdown).update(rendered)
        except NoMatches:
            return

    def _schedule_preview_refresh(self) -> None:
        if not self.show_preview or not self.is_mounted:
            return
        self._stop_preview_timer()
        self._preview_timer = self.set_timer(0.45, self._refresh_preview_pane)

    def _set_message(self, text: str) -> None:
        if not self.is_mounted:
            return
        try:
            self.query_one("#message-bar", Static).update(text)
        except NoMatches:
            return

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
        try:
            if self.query_one("#binder-tree", RocinTree).has_focus:
                return "BINDER"
            if self.query_one("#reference-editor", RocinEditor).has_focus:
                return "REF"
        except NoMatches:
            return "PAPYRUS"
        return "PAPYRUS"

    def _sync_focus_chrome(self) -> None:
        if not self.is_mounted:
            return
        pane = self._active_pane_name()
        try:
            self.query_one("#binder-pane").set_class(pane == "BINDER", "pane-active")
            self.query_one("#editor-shell").set_class(pane == "PAPYRUS", "pane-active")
            self.query_one("#reference-pane").set_class(pane == "REF", "pane-active")
        except NoMatches:
            return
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
        if not self.is_mounted:
            return
        try:
            editor = self.query_one("#main-editor", RocinEditor)
        except NoMatches:
            return
        row, col = editor.cursor_location
        mod = " *MOD" if editor.dirty else ""
        conflict = " !CONFLICT" if editor.conflict_mtime_ns is not None else ""
        status = f" [{editor.doc_status}]" if editor.doc_status else ""
        fm_tag = " [YAML]" if editor.show_frontmatter else ""
        tw_tag = " [TW]" if editor.typewriter_scroll else ""
        proj_label = self.workspace.name
        pane = self._active_pane_name()
        scene_words = editor.word_count
        total_draft = self._other_draft_words + scene_words if self._main_in_draft else self._other_draft_words
        if self._main_in_draft:
            word_display = f"{scene_words:,}w / {total_draft:,}w"
        else:
            word_display = f"{scene_words:,}w (Draft: {self._other_draft_words:,}w)"
        session_tag = ""
        if self._session_start_words is not None:
            delta = total_draft - self._session_start_words
            if self._session_word_goal > 0:
                sign = "+" if delta >= 0 else ""
                session_tag = f"  [{sign}{delta:,}/{self._session_word_goal:,}w]"
            elif delta != 0:
                sign = "+" if delta > 0 else ""
                session_tag = f"  [{sign}{delta:,}w]"
        bar = (
            f" ROCIN [{pane}]  {proj_label} ▸ {editor.doc_title}{status}{fm_tag}{tw_tag}   "
            f"Ln {row + 1}  Col {col + 1}   {word_display}{session_tag}{mod}{conflict}"
        )
        self.query_one("#status-bar", Static).update(bar)

        help_text = render_help_ribbon(self.help_level, self.pending_prefix)
        help_bar = self.query_one("#help-bar", Static)
        help_bar.update(help_text)
        help_bar.set_class(not bool(help_text), "hidden")

        binder_prefix = "● BINDER" if pane == "BINDER" else "BINDER"
        git_suffix = " [git]" if self._cached_is_git_repo else ""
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
                try:
                    note = self.workspace.load_note(fpath)
                except (OSError, ValueError):
                    continue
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
        if not self.is_mounted:
            return
        self._refresh_chrome()
        if event.text_area.id == "main-editor":
            self._schedule_preview_refresh()

    def on_text_area_selection_changed(self, event: RocinEditor.SelectionChanged) -> None:
        if not self.is_mounted:
            return
        self._refresh_chrome()

    def _process_chord_key(self, key: str) -> bool:
        """Unified WordStar chord state machine for both event interception and Ctrl-Q binding."""
        if len(self.screen_stack) > 1:
            return False

        if key in ("ctrl+j", "f1") and self.pending_prefix is None:
            self._cycle_help_level()
            return True

        # Direct single-key pane focus shortcuts (F2 Binder, F3 Editor, F4 Reference)
        if self.pending_prefix is None and key in ("f2", "f3", "f4"):
            if key == "f2":
                self.cmd_focus_binder()
            elif key == "f3":
                self.cmd_focus_editor()
            else:
                self.cmd_focus_reference()
            return True

        # Classic WordStar Ctrl-L: Find Next match in active editor
        if self.pending_prefix is None and key == "ctrl+l":
            self.cmd_find_next()
            return True

        # Escape from Binder or Reference pane jumps straight back to the main editor
        if key == "escape" and self.pending_prefix is None:
            main_ed = self.query_one("#main-editor", RocinEditor)
            if not main_ed.has_focus:
                main_ed.focus()
                self._set_message("Focused Editor.")
                return True
            return False

        if self.pending_prefix is not None:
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
            self.pending_prefix = key
            self._refresh_chrome()
            self._set_message(f"{CHORD_PREFIXES[key]} — press command key (or Esc to cancel)")
            return True

        return False

    def intercept_chord_key(self, event: events.Key) -> bool:
        """Intercept WordStar chord keys once per Key event before TextArea/Tree consume them."""
        if event is self._last_chord_event:
            return False
        self._last_chord_event = event
        if self._process_chord_key(event.key.lower()):
            event.prevent_default()
            event.stop()
            return True
        return False

    def action_chord_ctrl_q(self) -> None:
        """Override Textual's default Ctrl-Q quit binding so WordStar ^Q chords work."""
        self._process_chord_key("ctrl+q")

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


__all__ = ["RocinApp", "RocinTree", "_disable_ixon", "_restore_termios", "main"]

if __name__ == "__main__":
    main()
