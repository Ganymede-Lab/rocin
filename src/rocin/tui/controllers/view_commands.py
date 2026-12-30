"""Navigation, Ledger, Search/Replace, Outliner, Papyrus Deck, Layout & Formatting commands."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from textual.widgets import Tree

from rocin.core import (
    ActionOutcome,
    LedgerBlock,
    extract_ledger_blocks_with_titles,
    materialize_icloud_file,
)
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import (
    LedgerModal,
    OutlinerModal,
    PapyrusDeckModal,
    PapyrusWindowBuilderModal,
    ProjectReplaceModal,
    PromptModal,
    QuickOpenModal,
)
from rocin.tui.themes import THEME_LABELS, next_theme

if TYPE_CHECKING:
    from rocin.tui.controllers.protocol import RocinAppProtocol

    _MixinBase = RocinAppProtocol
else:
    _MixinBase = object


class ViewCommandsMixin(_MixinBase):
    """Mixin implementing Ctrl-Q, Ctrl-O, and Ctrl-P navigation, modal, view, and formatting commands."""

    def _exit_zen_if_active(self, *, restore_hud: bool = True) -> None:
        """Exit Zen Mode cleanly while restoring temporary Zen-hidden help/HUD flags."""
        if not self.zen_mode:
            return
        _, _, _, pre_help, pre_hud = self._pre_zen_state
        self.help_level = pre_help
        if restore_hud:
            self.show_papyrus_hud = pre_hud
        self.zen_mode = False

    def cmd_focus_binder(self) -> None:
        if not self.show_binder:
            self.show_binder = True
            self._exit_zen_if_active()
            self._apply_layout_visibility()
            self._save_preferences()
            self._refresh_chrome()
        tree = self.query_one("#binder-tree", Tree)
        tree.focus()
        if tree.cursor_line < 0:
            tree.action_cursor_down()
        self._set_message("Binder focused (↑/↓ move · Space expand · Enter open · Esc editor)")

    def cmd_focus_editor(self) -> None:
        self.query_one("#main-editor", RocinEditor).focus()
        self._set_message("Editor focused.")

    def cmd_focus_reference(self) -> None:
        if not self.show_reference or self.show_preview:
            self.show_preview = False
            self.show_reference = True
            self._exit_zen_if_active()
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
            if edited_paths:
                self._sync_after_disk_change(edited_paths, rebuild_binder=True)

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
        if not self._flush_dirty_editors():
            return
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
            self._sync_after_disk_change([self.workspace.scratchpad], rebuild_binder=False, refresh_words=False)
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
        if ed.dirty and not self._save_editor(ed, force=False):
            return
        note = self.workspace.load_note(ed.file_path)

        def on_done(outcome: ActionOutcome | None) -> None:
            if outcome is None:
                return
            if outcome.meta_changed and ed.file_path is not None:
                self._sync_after_disk_change([ed.file_path], rebuild_binder=True)
            if outcome.customize_window and ed.file_path is not None:
                fresh_note = self.workspace.load_note(ed.file_path)

                def on_built(saved: bool | None) -> None:
                    if saved and ed.file_path is not None:
                        self._sync_after_disk_change([ed.file_path], rebuild_binder=False, refresh_words=False)
                        self._set_message(f"Saved custom Papyrus Deck to {ed.file_path.name}")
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
        self._exit_zen_if_active()
        self._apply_layout_visibility()
        self._save_preferences()
        self._refresh_chrome()
        if self.show_binder:
            tree = self.query_one("#binder-tree", Tree)
            tree.focus()
            if tree.cursor_line < 0:
                tree.action_cursor_down()
            self._set_message("Binder opened & focused (↑/↓ move · Enter open · Esc editor)")
        else:
            self.query_one("#main-editor", RocinEditor).focus()
            self._set_message("Binder hidden.")

    def cmd_toggle_reference(self) -> None:
        self.show_reference = not self.show_reference
        if self.show_reference:
            self.show_preview = False
        self._exit_zen_if_active()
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

    def cmd_toggle_preview(self) -> None:
        self.show_preview = not self.show_preview
        if self.show_preview:
            self.show_reference = False
            self._exit_zen_if_active()
        self._apply_layout_visibility()
        self._refresh_chrome()
        if self.show_preview:
            self._refresh_preview_pane()
            self._set_message("Live Markdown & Ledger Preview ON (read-only · Ctrl-O M to close)")
        else:
            self._set_message("Live Markdown Preview closed.")
        self.query_one("#main-editor", RocinEditor).focus()

    def cmd_project_replace(self) -> None:
        if not self._flush_dirty_editors():
            return

        def on_done(result: dict[str, Any] | None) -> None:
            if not result:
                return
            action = result.get("action")
            if action == "open_note" and isinstance(result.get("path"), Path):
                self._open_in_main(result["path"])
                self.query_one("#main-editor", RocinEditor).focus()
                self._set_message(f"Opened {result['path'].name}")
                return
            if action == "replaced":
                summary = result.get("summary")
                if summary is not None:
                    self._sync_after_disk_change(summary.modified_paths, rebuild_binder=True)
                    err_suffix = (
                        f" · {len(summary.errors)} skipped (read-only/error)"
                        if summary.errors
                        else ""
                    )
                    self._set_message(
                        f"Replaced {summary.replacements} occurrence(s) across "
                        f"{summary.files_changed} note(s) ({summary.snapshots_created} snapshot(s) saved){err_suffix}."
                    )

        self.push_screen(
            ProjectReplaceModal(self.workspace, initial_find=self.last_search),
            on_done,
        )

    def cmd_outliner_dialog(self) -> None:
        self._autosave_tick()

        def on_done(result: dict[str, Any] | None) -> None:
            if not result:
                return
            if result.get("reordered"):
                self._rebuild_binder_tree()
                self._recompute_draft_words()
                self._refresh_chrome()
            action = result.get("action")
            target = result.get("path")
            if action == "open_main" and isinstance(target, Path):
                self._open_in_main(target)
                self.query_one("#main-editor", RocinEditor).focus()
                self._set_message(f"Opened {target.name} from Outliner")
            elif action == "open_reference" and isinstance(target, Path):
                self._open_in_reference(target)
                self._set_message(f"Opened {target.name} in Reference Split")

        self.push_screen(OutlinerModal(self.workspace, self.binder), on_done)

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
        self._refresh_theme_registry()
        self.active_theme = next_theme(self.active_theme, available=self._theme_order)
        self._apply_theme()
        self._save_preferences()
        label = self._theme_labels.get(self.active_theme, THEME_LABELS.get(self.active_theme, self.active_theme))
        self._set_message(f"Theme: {label}")

    def cmd_toggle_papyrus_hud(self) -> None:
        self.show_papyrus_hud = not self.show_papyrus_hud
        if self.show_papyrus_hud:
            self._exit_zen_if_active(restore_hud=False)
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
                self.show_preview,
                self.help_level,
                self.show_papyrus_hud,
            )
            self.show_binder = False
            self.show_reference = False
            self.show_preview = False
            self.help_level = 0
            self.show_papyrus_hud = False
            self.zen_mode = True
            self._set_message("Zen Mode ON (Ctrl-O Z to restore)")
        else:
            (
                self.show_binder,
                self.show_reference,
                self.show_preview,
                self.help_level,
                self.show_papyrus_hud,
            ) = self._pre_zen_state
            self.zen_mode = False
            if self.show_preview:
                self._refresh_preview_pane()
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
