"""Tests for Rocin Dataview engine, `scribe query` CLI, and interactive DataviewModal."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from rocin.cli import main as scribe_main
from rocin.core import (
    DataviewSyntaxError,
    create_project,
    extract_dataview_blocks,
    format_result_text,
    run_dataview_query,
)
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor


class TestDataviewEngineAndCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.ws = create_project("dv-novel", root_dir=self.root)

        self.s1 = self.ws.create_note(
            "The Frost Gate",
            template="scene",
            tags=[":act1"],
            extra_meta={"pov": "Kaelen Vance", "status": "draft", "act": 1, "rating": 4},
        )
        self.ws.save_note_text(self.s1.path, self.s1.content + "One two three four five six.\n")

        self.s2 = self.ws.create_note(
            "Council of Ash",
            template="scene",
            tags=[":act2"],
            extra_meta={"pov": "Mira Thorne", "status": "final", "act": 2, "rating": 5},
        )
        self.ws.save_note_text(self.s2.path, self.s2.content + "Short line.\n")

        self.s3 = self.ws.create_note(
            "The Northern Watch",
            template="scene",
            tags=[":act1"],
            extra_meta={"pov": "Kaelen Vance", "status": "revise", "act": 1, "rating": 3},
        )
        self.ws.save_note_text(self.s3.path, self.s3.content + "Winter storm over the tower.\n")

        self.c1 = self.ws.create_note(
            "Kaelen Vance",
            template="character",
            extra_meta={"role": "Scout", "faction": "Watch"},
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_table_query_where_sort_limit_and_aliases(self) -> None:
        q = (
            'TABLE title AS "Scene", pov, status, act, word_count '
            'FROM draft '
            'WHERE (status != "final" AND act = 1) '
            'SORT rating DESC '
            'LIMIT 2'
        )
        res = run_dataview_query(self.ws, q)
        self.assertEqual([c.label for c in res.columns], ["Scene", "Pov", "Status", "Act", "Word Count"])
        self.assertEqual([r.note.title for r in res.rows], ["The Frost Gate", "The Northern Watch"])

        formatted = format_result_text(res)
        self.assertIn("The Frost Gate", formatted)
        self.assertIn("Kaelen Vance", formatted)

    def test_contains_exists_list_mode_and_this_context(self) -> None:
        ctx = self.ws.load_note(self.s1.path)
        res = run_dataview_query(
            self.ws,
            'LIST title FROM draft WHERE pov = "{{this.pov}}" AND title CONTAINS "Watch"',
            context_note=ctx,
        )
        self.assertEqual(res.mode, "LIST")
        self.assertEqual([r.note.title for r in res.rows], ["The Northern Watch"])

        # FROM character + EXISTS
        res_char = run_dataview_query(self.ws, "TABLE title, role FROM character WHERE faction EXISTS")
        self.assertEqual([r.note.title for r in res_char.rows], ["Kaelen Vance"])

        # Bad query raises clean DataviewSyntaxError
        with self.assertRaises(DataviewSyntaxError):
            run_dataview_query(self.ws, "DROP TABLE notes")

    def test_extract_dataview_blocks_and_cli_query_command(self) -> None:
        # Supports ```ledger (primary) plus ```rocin and legacy ```dataview compatibility aliases
        multi = (
            "```ledger\nTABLE title FROM draft\n```\n"
            "```rocin\nLIST title FROM character\n```\n"
            "```dataview\nTABLE title FROM *\n```\n"
        )
        self.assertEqual(len(extract_dataview_blocks(multi)), 3)

        dash = self.ws.create_note("Master Outline", template="scene")
        block = 'TABLE title, pov, status FROM draft WHERE pov = "Kaelen Vance" SORT title ASC'
        self.ws.save_note_text(dash.path, dash.content + f"\n```ledger\n{block}\n```\n")

        extracted = extract_dataview_blocks(dash.path.read_text(encoding="utf-8"))
        self.assertEqual(extracted, [block])

        old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)
        out, err = io.StringIO(), io.StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                scribe_main(["-p", "dv-novel", "query", "--from-note", "Master Outline", "--json"])
        finally:
            if old_rocin is None:
                os.environ.pop("ROCIN_DIR", None)
            else:
                os.environ["ROCIN_DIR"] = old_rocin

        parsed = json.loads(out.getvalue())
        titles = [row["values"]["title"] for row in parsed["rows"]]
        self.assertEqual(titles, ["The Frost Gate", "The Northern Watch"])


class TestDataviewTUIModal(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

        self.ws = create_project("dv-tui", root_dir=self.root)
        self.s1 = self.ws.create_note(
            "Opening Watch",
            template="scene",
            extra_meta={"pov": "Kaelen", "status": "draft"},
        )
        self.c1 = self.ws.create_note("Kaelen", template="character")

    def tearDown(self) -> None:
        if self.old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self.old_rocin
        self.tmp.cleanup()

    async def test_dataview_modal_presets_ref_open_and_inline_yaml_edit(self) -> None:
        app = RocinApp(project="dv-tui")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            # Open Dataview Modal via Ctrl-Q D
            await pilot.press("ctrl+q", "d")
            await pilot.pause()
            modal = app.screen
            table = modal.query_one("#dv-table")
            self.assertEqual(table.row_count, 1)

            # Inline edit YAML on selected row via 'e'
            await pilot.press("e")
            await pilot.pause()
            prompt = app.screen
            prompt.query_one("#prompt-input").value = 'status=revise pov="Kaelen Vance"'
            await pilot.press("enter")
            await pilot.pause()

            reloaded = self.ws.load_note(self.s1.path)
            self.assertEqual(reloaded.meta.get("status"), "revise")
            self.assertEqual(reloaded.meta.get("pov"), "Kaelen Vance")

            # Switch to Preset 3 (Characters) and open Kaelen in Reference Split via 'r'
            await pilot.press("3")
            await pilot.pause()
            self.assertEqual(table.row_count, 1)
            await pilot.press("r")
            await pilot.pause()

            ref_ed = app.query_one("#reference-editor", RocinEditor)
            self.assertTrue(app.show_reference)
            self.assertEqual(ref_ed.file_path.resolve(), self.c1.path.resolve())
            # Main editor also reloaded the inline-edited YAML status
            main_ed = app.query_one("#main-editor", RocinEditor)
            self.assertEqual(main_ed.meta.get("status"), "revise")

    async def test_ledger_modal_cycles_multiple_note_blocks_with_zero(self) -> None:
        self.ws.save_note_text(
            self.s1.path,
            (
                "---\n"
                "type: scene\n"
                "title: Opening Watch\n"
                "pov: Kaelen\n"
                "status: draft\n"
                "---\n\n"
                "# Opening Watch\n\n"
                "## Draft Overview\n\n"
                "```ledger\n"
                "TABLE title, status FROM draft\n"
                "```\n\n"
                "```ledger\n"
                "TABLE title FROM characters\n"
                "```\n"
            ),
        )
        app = RocinApp(project="dv-tui")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            await pilot.press("ctrl+q", "d")
            await pilot.pause()
            modal = app.screen
            inp = modal.query_one("#dv-query")
            note_bar = modal.query_one("#dv-note-blocks")
            status = modal.query_one("#dv-status")
            self.assertIn("FROM draft", inp.value)
            # First block auto-named from ## Draft Overview; second falls back to FROM characters -> Characters
            bar_text = str(note_bar.render())
            self.assertIn('From "Opening Watch"', bar_text)
            self.assertIn("▸ 1. Draft Overview", bar_text)
            self.assertIn("2. Characters", bar_text)
            self.assertIn('Showing "Draft Overview" saved in Opening Watch (1/2', str(status.render()))

            # Press 0 to cycle to the 2nd fenced ledger block in the note
            await pilot.press("0")
            await pilot.pause()
            self.assertIn("FROM characters", inp.value)
            bar_text2 = str(note_bar.render())
            self.assertIn("▸ 2. Characters", bar_text2)
            self.assertIn('Showing "Characters" saved in Opening Watch (2/2', str(status.render()))

            # Press 0 again to wrap back to the 1st block
            await pilot.press("0")
            await pilot.pause()
            self.assertIn("FROM draft", inp.value)
            self.assertIn("▸ 1. Draft Overview", str(note_bar.render()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
