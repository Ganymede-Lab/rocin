"""Regression tests for Phase 1 solidification & P0 data-safety fixes."""

from __future__ import annotations

import io
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from rocin.cli import main as cli_main
from rocin.core import (
    PAPYRUS_ACTION_PRESETS,
    Binder,
    apply_project_replace,
    create_project,
    execute_papyrus_action,
    init_external_project,
    list_snapshots,
    parse_document,
    resolve_papyrus_deck,
)
from rocin.core.frontmatter import inject_tags_into_rendered
from rocin.core.icloud import icloud_placeholder_for
from rocin.core.io_utils import atomic_write_text, ensure_no_symlink_components
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import ConfirmModal


class _TempEnvMixin:
    def _setup_env(self) -> Path:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_rocin = os.environ.get("ROCIN_DIR")
        root = Path(self._tmp.name) / "Scribe"
        os.environ["ROCIN_DIR"] = str(root)
        return root

    def _teardown_env(self) -> None:
        if self._old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self._old_rocin
        self._tmp.cleanup()


class TestPhase1CoreAndCLI(_TempEnvMixin, unittest.TestCase):
    def setUp(self) -> None:
        self.root = self._setup_env()

    def tearDown(self) -> None:
        self._teardown_env()

    def test_scribe_projects_use_external_path_succeeds(self) -> None:
        repo = Path(self._tmp.name) / "my-external-novel"
        repo.mkdir()
        init_external_project(repo, root_dir=self.root)
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli_main(["projects", "use", str(repo)])
        self.assertIn("Active project set to external folder", buf.getvalue())

    def test_ensure_no_symlink_components_catches_relative_symlink_traversal(self) -> None:
        ws = create_project("rel-sym", root_dir=self.root)
        real_sub = ws.base_dir / "real_dir"
        real_sub.mkdir()
        link_sub = ws.base_dir / "link_dir"
        link_sub.symlink_to(real_sub)
        target = link_sub / "note.md"
        target.write_text("# Hi\n", encoding="utf-8")

        old_cwd = os.getcwd()
        try:
            os.chdir(ws.base_dir)
            with self.assertRaises(ValueError):
                ensure_no_symlink_components(Path("link_dir/note.md"), ws.base_dir)
        finally:
            os.chdir(old_cwd)

    def test_atomic_write_text_preserves_file_mode_and_uses_0644_for_new_files(self) -> None:
        new_file = Path(self._tmp.name) / "brand-new.md"
        atomic_write_text(new_file, "hello\n")
        self.assertEqual(stat.S_IMODE(new_file.stat().st_mode), 0o644)

        os.chmod(new_file, 0o640)
        atomic_write_text(new_file, "updated\n")
        self.assertEqual(stat.S_IMODE(new_file.stat().st_mode), 0o640)

    def test_malformed_yaml_refuses_destructive_field_update_and_preserves_block_list_tags(self) -> None:
        ws = create_project("yaml-safe", root_dir=self.root)
        bad = ws.draft_dir / "broken.md"
        raw_bad = "---\ntitle: [unclosed\npapyrus:\n  decks:\n    - title: KeepMe\n---\n\n# Safe Body\n\nProse.\n"
        bad.write_text(raw_bad, encoding="utf-8")

        # Read path remains safe & readable
        loaded = ws.load_note(bad)
        self.assertEqual(loaded.title, "Safe Body")
        self.assertIn("Prose.", loaded.body)

        # Write paths refuse to clobber malformed YAML frontmatter
        with self.assertRaises(ValueError):
            ws.update_note_fields(bad, {"status": "final"})
        with self.assertRaises(ValueError):
            ws.rename_note_title(bad, "Renamed")
        self.assertEqual(bad.read_text(encoding="utf-8"), raw_bad)

        # Block-list tags injection produces valid YAML without corrupting existing list items
        tpl = "---\ntype: scene\ntitle: Test\ntags:\n  - :scene\n  - :part1\n---\n\n# Test\n"
        injected = inject_tags_into_rendered(tpl, [":urgent", ":part1"])
        meta, _, has_fm = parse_document(injected, strict=True)
        self.assertTrue(has_fm)
        self.assertEqual(meta["tags"], [":scene", ":part1", ":urgent"])

    def test_project_replace_preserves_closing_delimiter_on_utf8_bom_file(self) -> None:
        ws = create_project("bom-replace", root_dir=self.root)
        bom_file = ws.draft_dir / "bom-scene.md"
        bom_file.write_text(
            '\ufeff---\ntitle: "BOM Scene"\nstatus: draft\n---\n\nFirst line with OLD_WORD.\n',
            encoding="utf-8",
        )
        summary = apply_project_replace(ws, "OLD_WORD", "NEW_WORD", create_snapshots=False)
        self.assertEqual(summary.files_changed, 1)
        after = bom_file.read_text(encoding="utf-8")
        meta, body, has_fm = parse_document(after, strict=True)
        self.assertTrue(has_fm)
        self.assertEqual(meta["title"], "BOM Scene")
        self.assertIn("First line with NEW_WORD.", body)

    def test_papyrus_batch_snapshot_preserves_label_in_presets_and_user_yaml(self) -> None:
        ws = create_project("batch-label", root_dir=self.root)
        scene = ws.create_note(
            "Act One",
            template="scene",
            extra_meta={
                "status": "draft",
                "papyrus": {
                    "title": "Batch Deck",
                    "actions": [
                        # Built-in preset (snapshot_label) + legacy user YAML batch step (label)
                        dict(PAPYRUS_ACTION_PRESETS["scene-command"][1]),
                        {
                            "key": "5",
                            "label": "Custom Batch",
                            "action": "batch",
                            "steps": [
                                {"action": "snapshot", "label": "custom-batch-tag"},
                            ],
                        },
                    ],
                },
            },
        )
        deck = resolve_papyrus_deck(ws, scene)
        for act in deck.actions:
            execute_papyrus_action(ws, scene, dict(scene.meta), act, widget_specs=deck.widgets)
        labels = [s.label for s in list_snapshots(ws, scene.path)]
        self.assertTrue(any("marked-revised" in lbl for lbl in labels), f"Missing marked-revised in {labels}")
        self.assertTrue(any("custom-batch-tag" in lbl for lbl in labels), f"Missing custom-batch-tag in {labels}")

    def test_trash_handles_icloud_stubs_and_dataless_files_cleanly(self) -> None:
        ws = create_project("icloud-trash", root_dir=self.root)
        # 1. Classic `.name.md.icloud` placeholder stub
        logical = ws.draft_dir / "offloaded.md"
        stub = icloud_placeholder_for(logical)
        stub.write_bytes(b"bplist00stubdata")

        archived_stub = ws.trash_note(logical, in_draft_binder=True)
        self.assertTrue(archived_stub.exists())
        self.assertFalse(stub.exists())

        listed = ws.list_trash()
        self.assertEqual(len(listed), 1)
        self.assertTrue(listed[0].evicted)
        self.assertEqual(listed[0].original_rel_path, "draft/offloaded.md")

        restored_logical = ws.restore_trashed_note(listed[0].trashed_name)
        # Restoring an `.icloud` stub must restore back to `.offloaded.md.icloud`, NOT overwrite `offloaded.md`!
        self.assertFalse(restored_logical.exists())
        self.assertTrue(icloud_placeholder_for(restored_logical).exists())
        self.assertEqual(icloud_placeholder_for(restored_logical).read_bytes(), b"bplist00stubdata")

        # 2. Modern macOS SF_DATALESS file (lives at logical path with no .icloud stub)
        dataless_file = ws.draft_dir / "dataless.md"
        dataless_file.write_text("# Dataless\n", encoding="utf-8")
        with patch("rocin.core.trash.is_dataless_file", return_value=True):
            archived_dl = ws.trash_note(dataless_file, in_draft_binder=True)
        self.assertTrue(archived_dl.exists())
        self.assertFalse(dataless_file.exists())


class TestPhase1TUISaveBarriers(_TempEnvMixin, unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.root = self._setup_env()

    def tearDown(self) -> None:
        self._teardown_env()

    async def test_conflict_blocks_silent_overwrite_on_open_switch_quit_and_reports_backup_failure(self) -> None:
        ws1 = create_project("guard-one", root_dir=self.root)
        ws2 = create_project("guard-two", root_dir=self.root)
        s1 = ws1.create_note("Scene Alpha", template="scene")
        s2 = ws1.create_note("Scene Beta", template="scene")
        ws2.create_note("Other Book", template="scene")
        Binder(ws1).save()
        Binder(ws2).save()

        app = RocinApp(project="guard-one")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ed = app.query_one("#main-editor", RocinEditor)
            ed.insert("\nLOCAL_UNSAVED_SENTINEL\n")

            # Make .snapshots/ read-only so conflict snapshot fails, then modify s1 externally!
            ws1.snapshots_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(ws1.snapshots_dir, 0o555)
            try:
                s1.path.write_text("---\ntitle: Scene Alpha\n---\n\nREMOTE_EDIT\n", encoding="utf-8")
                st = s1.path.stat()
                os.utime(s1.path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))

                # 1. Trying to open s2 must abort instead of wiping unsaved conflicted s1
                app._open_in_main(s2.path)
                await pilot.pause()
                self.assertEqual(ed.file_path.resolve(), s1.path.resolve())
                self.assertIn("LOCAL_UNSAVED_SENTINEL", ed.text)
                msg = str(app.query_one("#message-bar").render())
                self.assertIn("WARNING: could not back up", msg)
                self.assertNotIn("disk backed up to .snapshots/", msg)

                # 2. Switching projects must abort instead of clearing unsaved conflicted edits
                app._switch_to_project(proj="guard-two")
                await pilot.pause()
                self.assertEqual(app.workspace.project, "guard-one")
                self.assertIn("LOCAL_UNSAVED_SENTINEL", ed.text)

                # 3. Ctrl-K D (save & quit) must prompt ConfirmModal instead of silently exiting
                app.cmd_save_and_quit()
                await pilot.pause()
                self.assertIsInstance(app.screen, ConfirmModal)
                await pilot.press("escape")
                await pilot.pause()

                # 4. Ctrl-K Q (quit) must prompt ConfirmModal when dirty
                app.cmd_quit_app()
                await pilot.pause()
                self.assertIsInstance(app.screen, ConfirmModal)
                await pilot.press("escape")
                await pilot.pause()
            finally:
                os.chmod(ws1.snapshots_dir, 0o755)


if __name__ == "__main__":
    unittest.main()
