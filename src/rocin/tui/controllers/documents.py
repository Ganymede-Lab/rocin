"""Document loading, saving, iCloud materialization, and mtime conflict guard mixin."""

from __future__ import annotations

from pathlib import Path

from textual.css.query import NoMatches

from rocin.core import create_snapshot, is_icloud_evicted, materialize_icloud_file
from rocin.tui.editor import RocinEditor


class DocumentControllerMixin:
    """Mixin managing main/reference document buffers, autosave, and external conflict guards."""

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
        try:
            editor.load_file(path, show_frontmatter=self.show_frontmatter)
        except OSError as exc:
            self._set_message(f"Could not open {path.name}: {exc}")
            return
        self._refresh_active_schema()
        self._recompute_draft_words()
        self._apply_layout_visibility()
        self._refresh_chrome()
        self._refresh_preview_pane()

    def _open_in_reference(self, path: Path) -> None:
        if not self._ensure_local_file(path):
            return
        ref = self.query_one("#reference-editor", RocinEditor)
        if ref.dirty and ref.file_path is not None:
            self._save_editor(ref, force=False)
        try:
            ref.load_file(path, show_frontmatter=False)
        except OSError as exc:
            self._set_message(f"Could not open {path.name} in Reference: {exc}")
            return
        self.show_preview = False
        self.show_reference = True
        self._apply_layout_visibility()
        self._refresh_chrome()

    def _save_editor(self, editor: RocinEditor, force: bool = False) -> bool:
        if editor.file_path is None:
            return False
        if editor.has_external_change():
            disk_mtime = editor.disk_mtime_ns()
            if editor.conflict_mtime_ns != disk_mtime:
                try:
                    create_snapshot(self.workspace, editor.file_path, label="external-conflict")
                except (OSError, ValueError):
                    pass
                editor.conflict_mtime_ns = disk_mtime
            if not force:
                self._refresh_chrome()
                self._set_message(
                    f"CONFLICT: {editor.file_path.name} changed externally (disk backed up to .snapshots/). "
                    "Ctrl-K S to save yours · Ctrl-K H to diff/restore."
                )
                return False
        content = editor.serialize_full_text()
        try:
            self.workspace.save_note_text(editor.file_path, content)
        except (OSError, ValueError) as exc:
            self._refresh_chrome()
            self._set_message(f"Could not save {editor.file_path.name}: {exc}")
            return False
        had_conflict = editor.conflict_mtime_ns is not None
        editor.mark_saved()
        # Keep dual-pane same-file views immediately synchronized when the sibling pane is clean.
        try:
            other_id = "#reference-editor" if editor.id == "main-editor" else "#main-editor"
            other = self.query_one(other_id, RocinEditor)
            if (
                other.file_path is not None
                and not other.dirty
                and other.file_path.resolve() == editor.file_path.resolve()
            ):
                other.reload_preserving_cursor()
        except (NoMatches, OSError):
            pass
        self._recompute_draft_words()
        if editor.id == "main-editor":
            self._refresh_preview_pane()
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
            try:
                editor.reload_preserving_cursor()
            except OSError as exc:
                self._set_message(f"Could not reload {editor.file_path.name}: {exc}")
                return False
            self._recompute_draft_words()
            self._refresh_chrome()
            self._set_message(f"Reloaded {editor.file_path.name} (updated externally)")
            return True

        disk_mtime = editor.disk_mtime_ns()
        if editor.conflict_mtime_ns != disk_mtime:
            try:
                create_snapshot(self.workspace, editor.file_path, label="external-conflict")
            except (OSError, ValueError):
                pass
            editor.conflict_mtime_ns = disk_mtime
            self._refresh_chrome()
            self._set_message(
                f"CONFLICT: {editor.file_path.name} changed externally (disk backed up to .snapshots/). "
                "Ctrl-K S to save yours · Ctrl-K H to diff/restore."
            )
        return False

    def _autosave_tick(self) -> None:
        if not self.is_mounted:
            return
        saved = False
        for ed_id in ("#main-editor", "#reference-editor"):
            try:
                ed = self.query_one(ed_id, RocinEditor)
            except NoMatches:
                return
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
