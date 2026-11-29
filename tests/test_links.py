"""Tests for [[WikiLink]] extraction, cursor link following, and backlinks indexing + TUI."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from rocin.core import (
    count_backlinks,
    create_project,
    extract_wikilinks,
    find_backlinks,
    find_outgoing_links,
    resolve_wikilink,
    wikilink_at_cursor,
)
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import LinksModal


class TestWikiLinksCore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.ws = create_project("links-book", root_dir=self.root)
        self.ws.create_papyrus_type("vehicles", fields=["pilot"], scope="project")
        self.char = self.ws.create_note("Kaelen Vance", template="character")
        self.veh = self.ws.create_note(
            "Ramdeck",
            template="vehicles",
            extra_meta={"pilot": "Kaelen Vance"},
        )
        self.scene = self.ws.create_note(
            "Opening Watch",
            template="scene",
            extra_meta={"pov": "Kaelen Vance"},
        )
        self.ws.save_note_text(
            self.scene.path,
            self.scene.content + "He boarded the [[Ramdeck|his sloop]] before dawn, eyeing [[Missing Moon]].\n",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_extract_cursor_resolve_outgoing_and_backlinks(self) -> None:
        text = "Line zero\nHe boarded [[Ramdeck|the sloop]] with [[Kaelen Vance]].\n"
        links = extract_wikilinks(text)
        self.assertEqual([(l.target, l.alias) for l in links], [("Ramdeck", "the sloop"), ("Kaelen Vance", None)])

        # Cursor directly on [[Ramdeck|the sloop]] vs on [[Kaelen Vance]] vs on line without links
        self.assertEqual(wikilink_at_cursor(text, 1, 15), "Ramdeck")
        self.assertEqual(wikilink_at_cursor(text, 1, 45), "Kaelen Vance")
        self.assertIsNone(wikilink_at_cursor(text, 0, 2))

        # Resolve targets
        resolved = resolve_wikilink(self.ws, "ramdeck")
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.path.resolve(), self.veh.path.resolve())

        # Outgoing links on Opening Watch include [[Ramdeck]], unresolved [[Missing Moon]], and yaml:pov Kaelen Vance
        scene_note = self.ws.load_note(self.scene.path)
        outgoing = find_outgoing_links(self.ws, scene_note)
        targets = {w.target: w.resolved_note for w in outgoing}
        self.assertIsNotNone(targets["Ramdeck"])
        self.assertIsNone(targets["Missing Moon"])
        self.assertIsNotNone(targets["Kaelen Vance"])

        # Backlinks to Ramdeck come from Opening Watch via [[Ramdeck]]
        veh_note = self.ws.load_note(self.veh.path)
        veh_backlinks = find_backlinks(self.ws, veh_note)
        self.assertEqual(len(veh_backlinks), 1)
        self.assertEqual(veh_backlinks[0].source_note.title, "Opening Watch")
        self.assertEqual(veh_backlinks[0].via, "wikilink")

        # Backlinks to Kaelen Vance come from both Opening Watch (yaml:pov) and Ramdeck (yaml:pilot)
        char_note = self.ws.load_note(self.char.path)
        self.assertEqual(count_backlinks(self.ws, char_note), 2)
        char_bls = find_backlinks(self.ws, char_note)
        self.assertEqual({b.source_note.title for b in char_bls}, {"Opening Watch", "Ramdeck"})


class TestWikiLinksTUI(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

        self.ws = create_project("links-tui", root_dir=self.root)
        self.char = self.ws.create_note("Kaelen Vance", template="character")
        self.scene = self.ws.create_note(
            "Test Scene",
            template="scene",
            extra_meta={"pov": "Kaelen Vance"},
        )
        self.ws.save_note_text(
            self.scene.path,
            self.scene.content + "Look at [[Kaelen Vance]] right here.\n",
        )

    def tearDown(self) -> None:
        if self.old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self.old_rocin
        self.tmp.cleanup()

    async def test_follow_link_under_cursor_and_backlinks_modal(self) -> None:
        app = RocinApp(project="links-tui")
        async with app.run_test(size=(120, 42)) as pilot:
            await pilot.pause()
            main_ed = app.query_one("#main-editor", RocinEditor)
            ref_ed = app.query_one("#reference-editor", RocinEditor)

            # Move cursor onto the line with [[Kaelen Vance]] and press Ctrl-Q L -> opens in Reference Split!
            lines = main_ed.text.splitlines()
            link_row = next(i for i, ln in enumerate(lines) if "[[Kaelen Vance]]" in ln)
            main_ed.move_cursor((link_row, 12))
            await pilot.press("ctrl+q", "l")
            await pilot.pause()
            self.assertTrue(app.show_reference)
            assert ref_ed.file_path is not None
            self.assertEqual(ref_ed.file_path.resolve(), self.char.path.resolve())

            # Open Kaelen Vance in main Papyrus -> HUD tools line displays live backlink count!
            app._open_in_main(self.char.path)
            await pilot.pause()
            tools_text = str(app.query_one("#papyrus-hud-tools").render())
            self.assertIn("Links (2)", tools_text)  # 1 wikilink + 1 yaml:pov from Test Scene

            # Press Ctrl-K L -> opens LinksModal showing backlinks, press Enter -> jumps back to Test Scene!
            await pilot.press("ctrl+k", "l")
            await pilot.pause()
            self.assertIsInstance(app.screen, LinksModal)
            await pilot.press("enter")
            await pilot.pause()
            assert main_ed.file_path is not None
            self.assertEqual(main_ed.file_path.resolve(), self.scene.path.resolve())

            # Unresolved [[Vespera Station]]: Ctrl-Q L launches NewNoteModal pre-filled with
            # "Vespera Station" & focus on Papyrus Type, creating & opening it in Reference Split!
            from rocin.tui.modals import NewNoteModal

            main_ed.insert("\nHeading toward [[Vespera Station]] tonight.\n")
            await pilot.pause()
            lines = main_ed.text.splitlines()
            new_link_row = next(i for i, ln in enumerate(lines) if "[[Vespera Station]]" in ln)
            main_ed.move_cursor((new_link_row, 20))
            await pilot.press("ctrl+q", "l")
            await pilot.pause()
            nn = app.screen
            self.assertIsInstance(nn, NewNoteModal)
            self.assertEqual(nn.query_one("#nn-title").value, "Vespera Station")
            self.assertTrue(nn.query_one("#nn-template").has_focus)
            nn.query_one("#nn-template").value = "character"
            await pilot.press("enter")
            await pilot.pause()
            assert ref_ed.file_path is not None
            self.assertIn("vespera-station", ref_ed.file_path.name)
            self.assertEqual(ref_ed.doc_title, "Vespera Station")

            # Unresolved link in LinksModal (Ctrl-K L): Enter creates & opens in main Papyrus!
            main_ed.focus()
            main_ed.insert("\nAlso check [[Orphan Lore]].\n")
            await pilot.press("ctrl+k", "l")
            await pilot.pause()
            lm = app.screen
            self.assertIsInstance(lm, LinksModal)
            lv = lm.query_one("#links-list")
            orphan_idx = next(
                i for i, row in enumerate(lm._rows) if row[3] == "Orphan Lore"
            )
            lv.index = orphan_idx
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            nn2 = app.screen
            self.assertIsInstance(nn2, NewNoteModal)
            self.assertEqual(nn2.query_one("#nn-title").value, "Orphan Lore")
            await pilot.press("enter")
            await pilot.pause()
            assert main_ed.file_path is not None
            self.assertEqual(main_ed.doc_title, "Orphan Lore")


if __name__ == "__main__":
    unittest.main(verbosity=2)
