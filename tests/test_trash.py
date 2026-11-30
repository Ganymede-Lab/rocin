"""Tests for Trash manifest, recovery, retention, backlink warnings, CLI, and TrashModal."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path

from rocin.cli import main as cli_main
from rocin.core import (
    Binder,
    create_demo_project,
    create_project,
    save_config,
)
from rocin.tui.app import RocinApp
from rocin.tui.modals import ConfirmModal, TrashModal


class TestTrashAndRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

    def tearDown(self) -> None:
        if self._old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self._old_rocin
        self._tmp.cleanup()

    def test_trash_manifest_restore_binder_and_retention(self) -> None:
        ws = create_project("trash-book", root_dir=self.root)
        scene = ws.create_note("Chapter One", template="scene")
        char = ws.create_note("Don Quixote", template="character")
        binder = Binder(ws)
        binder.add_file(scene.path, title="Chapter One")

        # Trash both notes
        t_scene = ws.trash_note(scene.path, in_draft_binder=True)
        binder.remove_node(binder.draft[0].id)
        t_char = ws.trash_note(char.path, in_draft_binder=False)

        self.assertFalse(scene.path.exists())
        self.assertFalse(char.path.exists())
        items = ws.list_trash()
        self.assertEqual(len(items), 2)

        # Restore scene back to draft/ and binder.yaml
        restored_scene = ws.restore_trashed_note(t_scene.name, binder=binder)
        self.assertTrue(restored_scene.exists())
        self.assertEqual(restored_scene.parent.resolve(), ws.draft_dir.resolve())
        reloaded = Binder(ws)
        self.assertTrue(any(n.title == "Chapter One" for n in reloaded.draft))

        # Default retention_days=0 never auto-deletes
        purged, _ = ws.apply_trash_retention()
        self.assertEqual(purged, 0)
        self.assertEqual(len(ws.list_trash()), 1)

        # Backdate remaining trashed item to 45 days ago and test --older-than & opt-in retention
        manifest = ws._load_trash_manifest()
        old_stamp = (datetime.now() - timedelta(days=45)).isoformat(timespec="seconds")
        manifest[t_char.name]["trashed_at"] = old_stamp
        ws._save_trash_manifest(manifest)

        count, _, old_count = ws.trash_summary()
        self.assertEqual(count, 1)
        self.assertEqual(old_count, 1)

        # Opt-in retention policy cleans old item
        save_config({"trash_retention_days": 30}, root_dir=self.root)
        purged2, freed2 = ws.apply_trash_retention()
        self.assertEqual(purged2, 1)
        self.assertGreater(freed2, 0)
        self.assertEqual(ws.list_trash(), [])

    def test_trash_security_blocks_traversal_and_symlinks(self) -> None:
        ws = create_project("trash-sec", root_dir=self.root)
        ws.trash_dir.mkdir(parents=True, exist_ok=True)
        outside = self.root / "secret.md"
        outside.write_text("secret", encoding="utf-8")
        link = ws.trash_dir / "evil.md"
        link.symlink_to(outside)

        with self.assertRaises(ValueError):
            ws.delete_trashed_note("../secret.md")
        with self.assertRaises(ValueError):
            ws.delete_trashed_note("evil.md")
        self.assertTrue(outside.exists())

    def test_scribe_trash_cli_list_restore_empty(self) -> None:
        ws = create_project("trash-cli", root_dir=self.root)
        s1 = ws.create_note("Cut Scene", template="scene")
        s2 = ws.create_note("Old Draft", template="scene")
        ws.trash_note(s1.path, in_draft_binder=True)
        ws.trash_note(s2.path, in_draft_binder=True)

        buf = io.StringIO()
        with redirect_stdout(buf):
            cli_main(["-p", "trash-cli", "trash", "list"])
        out = buf.getvalue()
        self.assertIn("Cut Scene", out)
        self.assertIn("2 archived note(s)", out)

        buf_r = io.StringIO()
        with redirect_stdout(buf_r):
            cli_main(["-p", "trash-cli", "trash", "restore", "Cut Scene"])
        self.assertIn("Restored 'Cut Scene'", buf_r.getvalue())
        self.assertEqual(len(ws.list_trash()), 1)

        buf_e = io.StringIO()
        with redirect_stdout(buf_e):
            cli_main(["-p", "trash-cli", "trash", "empty"])
        self.assertIn("Permanently deleted 1 trashed note(s)", buf_e.getvalue())
        self.assertEqual(ws.list_trash(), [])

    async def test_tui_trash_modal_restore_and_backlink_warning(self) -> None:
        ws, _ = create_demo_project(root_dir=self.root)
        rocinante = ws.base_dir / "steeds" / "rocinante.md"

        app = RocinApp(project="la-mancha")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            # Select Rocinante (which has 5 backlinks) and trigger Ctrl-K X -> backlink warning shown
            app._selected_binder_node_id = None
            app._selected_binder_path = rocinante
            await pilot.press("ctrl+k", "x")
            await pilot.pause()
            self.assertIsInstance(app.screen, ConfirmModal)
            confirm_text = "\n".join(str(w.render()) for w in app.screen.query("Static, Label"))
            self.assertIn("Warning:", confirm_text)
            self.assertIn("link to 'Rocinante'", confirm_text)

            # Confirm trash -> Trash (1) appears and file is archived
            await pilot.press("y")
            await pilot.pause()
            self.assertFalse(rocinante.exists())
            self.assertEqual(len(ws.list_trash()), 1)

            # Open Trash modal with Ctrl-K T and press R to restore Rocinante
            await pilot.press("ctrl+k", "t")
            await pilot.pause()
            self.assertIsInstance(app.screen, TrashModal)
            await pilot.press("r")
            await pilot.pause()
            self.assertTrue(rocinante.exists())
            self.assertEqual(len(ws.list_trash()), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
