"""Headless Textual pilot tests for Rocin TUI WordStar chords and Binder."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from rocin.core import create_project
from rocin.core.frontmatter import parse_document
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor


class TestRocinTUI(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

        self.ws = create_project("pilot-book", root_dir=self.root)
        self.scene = self.ws.create_note(
            "Chapter One Scene",
            template="scene",
            extra_meta={"pov": "Kaelen Vance", "custom_arc": "north"},
        )
        self.ws.save_note_text(
            self.scene.path,
            self.scene.content + "Frost gathered on the gate.\n",
        )

    def tearDown(self) -> None:
        if self.old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self.old_rocin
        self.tmp.cleanup()

    async def test_wordstar_chords_themes_frontmatter_and_save(self) -> None:
        app = RocinApp(project="pilot-book")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            editor = app.query_one("#main-editor", RocinEditor)

            # Clean Prose View hides raw frontmatter by default
            self.assertFalse(editor.show_frontmatter)
            self.assertNotIn("pov: Kaelen Vance", editor.text)
            self.assertIn("Frost gathered on the gate.", editor.text)

            # Cycle Help Level with Ctrl-J (1 -> 2 -> 0 -> 1) and verify [Key] brackets render literally
            self.assertEqual(app.help_level, 1)
            await pilot.press("ctrl+j")
            self.assertEqual(app.help_level, 2)
            help_rendered = str(app.query_one("#help-bar").render())
            self.assertIn("[S]ave", help_rendered)
            self.assertIn("[B]inder", help_rendered)
            await pilot.press("ctrl+j")
            self.assertEqual(app.help_level, 0)
            await pilot.press("ctrl+j")
            self.assertEqual(app.help_level, 1)

            # Default theme is warm paperback `paper`, cycling immediately to `sepia-night`
            self.assertEqual(app.active_theme, "paper")
            self.assertEqual(editor.theme, "rocin-paper")

            # Cycle Theme via Ctrl-O T
            await pilot.press("ctrl+o", "t")
            self.assertEqual(app.active_theme, "sepia-night")
            self.assertEqual(editor.theme, "rocin-sepia-night")

            # Toggle Binder (Ctrl-O B) and Reference Split (Ctrl-O R)
            self.assertTrue(app.show_binder)
            await pilot.press("ctrl+o", "b")
            self.assertFalse(app.show_binder)
            await pilot.press("ctrl+o", "r")
            self.assertTrue(app.show_reference)

            # Toggle Zen Mode (Ctrl-O Z) and restore
            await pilot.press("ctrl+o", "z")
            self.assertTrue(app.zen_mode)
            self.assertFalse(app.show_reference)
            await pilot.press("ctrl+o", "z")
            self.assertFalse(app.zen_mode)
            self.assertTrue(app.show_reference)

            # Inline Markdown formatting chord: Ctrl-P D inserts scene break
            editor.focus()
            await pilot.press("ctrl+q", "c")  # jump bottom
            await pilot.press("ctrl+p", "d")  # scene break
            self.assertIn("* * *", editor.text)

            # Save via Ctrl-K S and verify custom YAML keys survived intact!
            await pilot.press("ctrl+k", "s")
            saved_raw = self.scene.path.read_text(encoding="utf-8")
            meta, body, has_fm = parse_document(saved_raw)
            self.assertTrue(has_fm)
            self.assertEqual(meta["pov"], "Kaelen Vance")
            self.assertEqual(meta["custom_arc"], "north")
            self.assertIn("* * *", body)

            # Toggle Raw YAML Frontmatter view (Ctrl-O F)
            await pilot.press("ctrl+o", "f")
            self.assertTrue(editor.show_frontmatter)
            self.assertIn("pov: Kaelen Vance", editor.text)

            # Direct pane focus chords: Ctrl-Q B (Binder), Esc (back to Editor), Ctrl-Q V (Ref Split), F2
            await pilot.press("ctrl+q", "b")
            self.assertTrue(app.query_one("#binder-tree").has_focus)
            await pilot.press("escape")
            self.assertTrue(editor.has_focus)
            await pilot.press("f2")
            self.assertTrue(app.query_one("#binder-tree").has_focus)
            await pilot.press("ctrl+q", "v")
            self.assertTrue(app.query_one("#reference-editor").has_focus)
            await pilot.press("ctrl+q", "e")
            self.assertTrue(editor.has_focus)


if __name__ == "__main__":
    unittest.main(verbosity=2)
