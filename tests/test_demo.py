"""Tests for the built-in Don Quixote ('la-mancha') demo project and CLI."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from rocin.cli import main as cli_main
from rocin.core import (
    DEMO_PROJECT_NAME,
    Binder,
    create_demo_project,
    extract_dataview_blocks,
    find_backlinks,
    load_config,
    resolve_papyrus_windows,
    run_dataview_query,
    validate_workspace_schemas,
)
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor


class TestDemoProject(unittest.IsolatedAsyncioTestCase):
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

    def test_demo_project_contents_schemas_ledger_and_backlinks(self) -> None:
        ws, created = create_demo_project(root_dir=self.root)
        self.assertTrue(created)
        self.assertEqual(ws.project, DEMO_PROJECT_NAME)

        # Schemas validate cleanly with zero issues
        issues = validate_workspace_schemas(ws)
        self.assertEqual(issues, [])

        # Hierarchical Binder has Part I folder + Manuscript Ledger
        binder = Binder(ws)
        self.assertEqual(binder.draft[0].node_type, "folder")
        self.assertIn("Part I", binder.draft[0].title)
        self.assertEqual(len(binder.draft[0].children), 2)

        # Embedded Ledger queries inside Manuscript Ledger execute cleanly
        ledger_note = ws.load_note(ws.draft_dir / "03-manuscript-ledger.md")
        blocks = extract_dataview_blocks(ledger_note.content)
        self.assertEqual(len(blocks), 2)
        draft_res = run_dataview_query(ws, blocks[0])
        self.assertEqual(len(draft_res.rows), 3)
        steeds_res = run_dataview_query(ws, blocks[1])
        steed_titles = [r.note.title for r in steeds_res.rows]
        self.assertEqual(steed_titles, ["Dapple", "Rocinante"])

        # Backlinks on Rocinante pick up prose [[Rocinante]] links
        rocinante = ws.load_note(ws.base_dir / "steeds" / "rocinante.md")
        backlinks = find_backlinks(ws, rocinante)
        sources = {b.source_note.title for b in backlinks}
        self.assertIn("The Knight of La Mancha", sources)
        self.assertIn("The Windmills of Montiel", sources)

        # Dual-window Papyrus Deck on Scene 1 with working actions
        s1 = ws.load_note(ws.draft_dir / "01-the-knight-of-la-mancha.md")
        windows = resolve_papyrus_windows(ws, s1)
        self.assertEqual([w.title for w in windows], ["Scene Desk", "Research Hub"])
        self.assertEqual(len(windows[0].actions), 3)
        self.assertEqual(len(windows[1].actions), 2)

        # Idempotent by default (does not overwrite user edits)
        s1.path.write_text(s1.content + "\nCustom user line.\n", encoding="utf-8")
        _, created_again = create_demo_project(root_dir=self.root)
        self.assertFalse(created_again)
        self.assertIn("Custom user line.", s1.path.read_text(encoding="utf-8"))

        # overwrite=True restores pristine demo
        _, recreated = create_demo_project(root_dir=self.root, overwrite=True)
        self.assertTrue(recreated)
        self.assertNotIn("Custom user line.", s1.path.read_text(encoding="utf-8"))

    def test_scribe_projects_demo_cli(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli_main(["projects", "demo"])
        self.assertIn("Created Don Quixote demo project 'la-mancha'", buf.getvalue())
        self.assertEqual(load_config(self.root).get("active_project"), "la-mancha")

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            cli_main(["projects", "demo"])
        self.assertIn("already exists", buf2.getvalue())

    async def test_tui_opens_la_mancha_demo_with_papyrus_hud(self) -> None:
        create_demo_project(root_dir=self.root)
        app = RocinApp(project="la-mancha")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            editor = app.query_one("#main-editor", RocinEditor)
            self.assertEqual(editor.doc_title, "The Knight of La Mancha")
            hud_text = str(app.query_one("#papyrus-hud-fields").render())
            self.assertIn("Don Quixote", hud_text)
            self.assertIn("Word Goal", hud_text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
