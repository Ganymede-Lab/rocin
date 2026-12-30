"""File, Binder, Snapshot, Properties, WikiLinks, Trash, and Compile command handlers."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from rocin.core import (
    build_papyrus_preset,
    count_backlinks,
    create_snapshot,
    resolve_wikilink,
    wikilink_at_cursor,
)
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import (
    CompileModal,
    ConfirmModal,
    LinksModal,
    MoveToFolderModal,
    NewNoteModal,
    PapyrusWindowBuilderModal,
    PromptModal,
    PropertiesModal,
    SnapshotModal,
    TrashModal,
)

if TYPE_CHECKING:
    from rocin.tui.controllers.protocol import RocinAppProtocol

    _MixinBase = RocinAppProtocol
else:
    _MixinBase = object


class BinderCommandsMixin(_MixinBase):
    """Mixin implementing Ctrl-K file, Binder, Trash, Snapshot, YAML, Links, and Compile commands."""

    def cmd_save_active(self) -> None:
        ed = self._active_editor()
        if ed.file_path is None:
            self._set_message("Nothing to save.")
            return
        had_conflict = ed.conflict_mtime_ns is not None or ed.has_external_change()
        if self._save_editor(ed, force=True):
            self._refresh_active_schema()
            self._rebuild_binder_tree()
            self._refresh_chrome()
            if not had_conflict:
                self._set_message(f"Saved {ed.file_path.name if ed.file_path else ''}")

    def cmd_save_and_quit(self) -> None:
        if self._flush_dirty_editors():
            self._save_preferences()
            self.exit()
            return

        def on_confirm(confirmed: bool | None) -> None:
            if confirmed:
                self._save_preferences()
                self.exit()

        self.push_screen(
            ConfirmModal(
                "Unsaved Changes",
                "Could not save active edits (external conflict or write error).\n\n"
                "Quit anyway and discard unsaved changes?",
            ),
            on_confirm,
        )

    def cmd_quit_app(self) -> None:
        if not self._has_dirty_editors():
            self._save_preferences()
            self.exit()
            return

        def on_confirm(confirmed: bool | None) -> None:
            if confirmed:
                self._save_preferences()
                self.exit()

        self.push_screen(
            ConfirmModal(
                "Quit Without Saving?",
                "You have unsaved edits in an open pane.\n\n"
                "Quit and discard unsaved changes? (Use Ctrl-K D to save and quit.)",
            ),
            on_confirm,
        )

    def cmd_new_note(self, initial_title: str = "", open_in_reference: bool = False) -> None:
        templates = sorted(self.workspace.discover_templates().keys())
        default_tpl = "scene" if (self.workspace.is_project and "scene" in templates) else "entry"

        def on_done(result: dict[str, Any] | None) -> None:
            if not result:
                return
            window_preset = str(result.get("papyrus_window") or "default").strip().lower()
            extra_meta = dict(result.get("extra_meta") or {})
            extra_vars = {k: str(v) for k, v in extra_meta.items()}
            preset_dict = build_papyrus_preset(
                window_preset, kind=result["template"], workspace=self.workspace
            )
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
            except (ValueError, KeyError, OSError) as exc:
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
                        self._sync_after_disk_change([note.path], rebuild_binder=False, refresh_words=False)
                        target_ed.move_cursor_to_body()
                        self._set_message(f"Created {note.rel_path} with custom Papyrus Deck (Ctrl-O P)")
                    else:
                        self._set_message(f"Created {note.rel_path}")
                    target_ed.focus()

                self.push_screen(PapyrusWindowBuilderModal(self.workspace, note), on_built)
            elif open_in_reference:
                self._set_message(f"Created {note.rel_path} in Reference Split")
            elif preset_dict is not None:
                self._set_message(f"Created {note.rel_path} with '{window_preset}' Papyrus Deck (Ctrl-O P)")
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

    def cmd_rename_node(self) -> None:
        node = self.binder.find_node(self._selected_binder_node_id) if self._selected_binder_node_id else None
        ref_path = self._selected_binder_path

        if node is None and (ref_path is None or ref_path.resolve() == self.workspace.scratchpad.resolve()):
            self._set_message("Highlight a Binder folder or note first to rename it.")
            return

        try:
            current_title = node.title if node is not None else self.workspace.load_note(ref_path).title
        except (OSError, ValueError) as exc:
            self._set_message(f"Could not read note: {exc}")
            return

        def on_done(new_title: str | None) -> None:
            if not new_title:
                return
            self._autosave_tick()
            try:
                if node is not None:
                    self.binder.rename_node(node.id, new_title)
                    paths = [self.workspace.base_dir / node.path] if (node.node_type == "file" and node.path) else []
                    self._sync_after_disk_change(paths, rebuild_binder=True, select_node_id=node.id)
                elif ref_path is not None:
                    self.workspace.rename_note_title(ref_path, new_title)
                    self._sync_after_disk_change([ref_path], rebuild_binder=True)
            except (ValueError, RuntimeError, OSError) as exc:
                self._set_message(f"Rename failed: {exc}")
                return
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
                    self._sync_after_disk_change([full], rebuild_binder=True)
                    if self.query_one("#main-editor", RocinEditor).file_path is None:
                        self._open_initial_document()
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
                self._sync_after_disk_change([ref_path], rebuild_binder=True)
                if self.query_one("#main-editor", RocinEditor).file_path is None:
                    self._open_initial_document()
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
        if ed.dirty and not self._save_editor(ed, force=False):
            return

        def on_done(label: str | None) -> None:
            if label is None:
                return
            if ed.file_path is None:
                return
            try:
                snap = create_snapshot(self.workspace, ed.file_path, label=label)
            except (OSError, ValueError) as exc:
                self._set_message(f"Snapshot failed: {exc}")
                return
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
        if ed.dirty and not self._save_editor(ed, force=False):
            return

        def on_done(msg: str | None) -> None:
            if msg and ed.file_path is not None:
                self._sync_after_disk_change([ed.file_path], rebuild_binder=False, refresh_words=True)
                self._set_message(msg)

        self.push_screen(SnapshotModal(self.workspace, ed.file_path), on_done)

    def cmd_properties_dialog(self) -> None:
        ed = self._active_editor()
        if ed.file_path is None or not ed.file_path.exists():
            self._set_message("No active file for YAML properties.")
            return
        if ed.dirty and not self._save_editor(ed, force=False):
            return
        note = self.workspace.load_note(ed.file_path)

        def on_done(changed: bool | None) -> None:
            if changed and ed.file_path is not None:
                self._sync_after_disk_change([ed.file_path], rebuild_binder=True)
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
