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

        # Schemas validate cleanly with zero issues and custom list-style schemas parse their fields
        issues = validate_workspace_schemas(ws)
        self.assertEqual(issues, [])
        from rocin.core import discover_schemas
        schemas = discover_schemas(ws)
        self.assertIn("steeds", schemas)
        self.assertGreaterEqual(len(schemas["steeds"].fields), 4)
        self.assertIn("places", schemas)
        self.assertGreaterEqual(len(schemas["places"].fields), 3)

        # Hierarchical Binder has Start Here guide, Part I folder, and Manuscript Ledger
        binder = Binder(ws)
        self.assertEqual(binder.draft[0].node_type, "file")
        self.assertIn("Start Here", binder.draft[0].title)
        self.assertEqual(binder.draft[1].node_type, "folder")
        self.assertIn("Part I", binder.draft[1].title)
        self.assertEqual(len(binder.draft[1].children), 2)

        # Embedded Ledger queries inside Manuscript Ledger execute cleanly
        ledger_note = ws.load_note(ws.draft_dir / "03-manuscript-ledger.md")
        blocks = extract_dataview_blocks(ledger_note.content)
        self.assertEqual(len(blocks), 2)
        draft_res = run_dataview_query(ws, blocks[0])
        self.assertEqual(len(draft_res.rows), 4)
        steeds_res = run_dataview_query(ws, blocks[1])
        steed_titles = [r.note.title for r in steeds_res.rows]
        self.assertEqual(steed_titles, ["Dapple", "Rocinante"])

        # Backlinks on Rocinante pick up prose [[Rocinante]] links
        rocinante = ws.load_note(ws.base_dir / "steeds" / "rocinante.md")
        backlinks = find_backlinks(ws, rocinante)
        sources = {b.source_note.title for b in backlinks}
        self.assertIn("The Knight of La Mancha", sources)
        self.assertIn("The Windmills of Montiel", sources)

        # Dual-deck Papyrus Deck on Scene 1 uses canonical `papyrus.decks:` with working tables and actions
        s1 = ws.load_note(ws.draft_dir / "01-the-knight-of-la-mancha.md")
        self.assertIn("decks", s1.meta.get("papyrus", {}))
        self.assertNotIn("windows", s1.meta.get("papyrus", {}))
        windows = resolve_papyrus_windows(ws, s1)
        self.assertEqual([w.title for w in windows], ["Scene Desk", "Research Hub"])
        self.assertEqual(len(windows[0].actions), 3)
        self.assertEqual(len(windows[1].actions), 2)
        self.assertEqual(windows[0].tables[0].label, "Draft Scenes")
        self.assertEqual(windows[0].actions[0].params.get("target"), "{{this.pov}}")
        self.assertEqual(windows[1].tables[0].label, "World & Lore")
        self.assertEqual(windows[1].actions[1].params.get("target"), "{{this.pov}}")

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
            self.assertEqual(editor.doc_title, "Start Here — Example Project")
            hud_text = str(app.query_one("#papyrus-hud-fields").render())
            self.assertIn("Don Quixote", hud_text)
            self.assertIn("Word Goal", hud_text)

    async def test_first_run_welcome_modal_opens_demo_in_place_and_does_not_repeat(self) -> None:
        from rocin.tui.modals import WelcomeModal

        app = RocinApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            self.assertIsInstance(app.screen, WelcomeModal)

            # Pressing 1 creates and switches into la-mancha in place (no restart needed)
            await pilot.press("1")
            await pilot.pause()
            self.assertEqual(app.workspace.project, DEMO_PROJECT_NAME)
            editor = app.query_one("#main-editor", RocinEditor)
            self.assertEqual(editor.doc_title, "Start Here — Example Project")
            self.assertTrue(load_config(self.root).get("onboarded"))

        # Subsequent bare launch does not show WelcomeModal again
        app2 = RocinApp()
        async with app2.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            self.assertNotIsInstance(app2.screen, WelcomeModal)
            self.assertEqual(app2.workspace.project, DEMO_PROJECT_NAME)

    async def test_first_run_welcome_modal_can_create_new_project(self) -> None:
        from rocin.tui.modals import PromptModal, WelcomeModal

        app = RocinApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            self.assertIsInstance(app.screen, WelcomeModal)

            await pilot.press("2")
            await pilot.pause()
            self.assertIsInstance(app.screen, PromptModal)
            app.screen.query_one("#prompt-input").value = "winter-crown"
            await pilot.press("enter")
            await pilot.pause()

            self.assertEqual(app.workspace.project, "winter-crown")
            self.assertTrue(load_config(self.root).get("onboarded"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
