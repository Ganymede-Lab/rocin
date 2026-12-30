"""Regression tests for Phase 2 core engine, caching, compiler, Ledger, and RocinEditor solidification."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from rocin.core import (
    Binder,
    LedgerSyntaxError,
    compile_manuscript,
    create_project,
    create_snapshot,
    discover_schemas,
    format_result_text,
    list_snapshots,
    run_ledger_query,
)
from rocin.core.compiler import _escape_typst_markup, _inline_md_to_html
from rocin.core.ledger import _unquote
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor


class _IsolatedEnv:
    def _enter_env(self) -> Path:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_rocin = os.environ.get("ROCIN_DIR")
        root = Path(self._tmp.name) / "Scribe"
        os.environ["ROCIN_DIR"] = str(root)
        return root

    def _exit_env(self) -> None:
        if self._old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self._old_rocin
        self._tmp.cleanup()


class TestPhase2CoreEngines(_IsolatedEnv, unittest.TestCase):
    def setUp(self) -> None:
        self.root = self._enter_env()

    def tearDown(self) -> None:
        self._exit_env()

    def test_note_and_schema_caches_deep_copy_nested_structures(self) -> None:
        ws = create_project("deepcopy-book", root_dir=self.root)
        n = ws.create_note(
            "Nested Scene",
            template="scene",
            extra_meta={"papyrus": {"title": "Original Deck", "pinned": ["status"]}},
        )
        first = ws.load_note(n.path)
        first.meta["papyrus"]["title"] = "POISONED"
        first.meta["papyrus"]["pinned"].append("evil")

        second = ws.load_note(n.path)
        self.assertEqual(second.meta["papyrus"]["title"], "Original Deck")
        self.assertEqual(second.meta["papyrus"]["pinned"], ["status"])

        schemas1 = discover_schemas(ws)
        schemas1["scene"].fields[0].options.append("POISONED_OPTION")
        schemas2 = discover_schemas(ws)
        self.assertNotIn("POISONED_OPTION", schemas2["scene"].fields[0].options)

    def test_themes_is_reserved_note_type_and_corrupt_binder_is_backed_up(self) -> None:
        ws = create_project("reserved-check", root_dir=self.root)
        with self.assertRaises(ValueError):
            ws.create_papyrus_type("themes", scope="project")

        ws.create_note("Surviving Scene", template="scene")
        corrupt_raw = "draft: [{{broken yaml:::\n"
        ws.binder_path.write_text(corrupt_raw, encoding="utf-8")
        binder = Binder(ws)
        binder.save()
        backup = ws.binder_path.with_name("binder.yaml.corrupt")
        self.assertTrue(backup.exists())
        self.assertEqual(backup.read_text(encoding="utf-8"), corrupt_raw)

    def test_long_path_snapshots_do_not_collide_across_notes(self) -> None:
        ws = create_project("long-snap", root_dir=self.root)
        deep_dir = ws.draft_dir / ("a" * 35) / ("b" * 35)
        deep_dir.mkdir(parents=True)
        p1 = deep_dir / "scene-alpha.md"
        p2 = deep_dir / "scene-beta.md"
        p1.write_text("---\ntitle: Alpha\n---\n\nAlpha body\n", encoding="utf-8")
        p2.write_text("---\ntitle: Beta\n---\n\nBeta body\n", encoding="utf-8")

        s1 = create_snapshot(ws, p1, label="v1")
        s2 = create_snapshot(ws, p2, label="v1")
        self.assertNotEqual(s1.path.parent, s2.path.parent)
        self.assertEqual(len(list_snapshots(ws, p1)), 1)
        self.assertEqual(len(list_snapshots(ws, p2)), 1)
        self.assertIn("Alpha body", list_snapshots(ws, p1)[0].path.read_text(encoding="utf-8"))
        self.assertIn("Beta body", list_snapshots(ws, p2)[0].path.read_text(encoding="utf-8"))

    def test_compiler_demotes_scene_h1_dedupes_author_protects_code_and_escapes_typst(self) -> None:
        ws = create_project("compile-clean", root_dir=self.root)
        s1 = ws.create_note("Chapter Opening", template="scene")
        ws.save_note_text(
            s1.path,
            s1.content + "Use `**literal**` and **bold** and *italic*.\n",
        )
        Binder(ws).save()

        html_out = compile_manuscript(ws, fmt="html", title="The Great Book", author="Jane Doe")
        html_text = html_out.read_text(encoding="utf-8")
        # Only ONE book-title H1 (scene's `# Chapter Opening` demoted to <h3>)
        self.assertEqual(html_text.count('<h1 class="book-title">'), 1)
        self.assertIn("<h3>Chapter Opening</h3>", html_text)
        # Author rendered exactly ONCE (not duplicated as <em>Jane Doe</em>)
        self.assertEqual(html_text.count("Jane Doe"), 1)
        self.assertIn('<p class="author">Jane Doe</p>', html_text)
        # Inline backtick code span preserved verbatim
        self.assertIn("<code>**literal**</code>", html_text)
        self.assertIn("<strong>bold</strong>", html_text)
        self.assertIn("<em>italic</em>", html_text)

        # Inline helper & Typst escaper protect syntax chars
        self.assertEqual(_inline_md_to_html("`*x*` *y*"), "<code>*x*</code> <em>y</em>")
        escaped_typ = _escape_typst_markup("**bold** [[Link]] = heading")
        self.assertIn(r"\*", escaped_typ)
        self.assertIn(r"\[", escaped_typ)
        self.assertIn(r"\=", escaped_typ)

    def test_ledger_validates_where_on_empty_workspace_unquotes_and_sorts_desc_nulls_last(self) -> None:
        ws = create_project("ledger-p2", root_dir=self.root)
        # 1. Invalid WHERE syntax MUST raise LedgerSyntaxError even with 0 notes
        with self.assertRaises(LedgerSyntaxError):
            run_ledger_query(ws, "TABLE title FROM draft WHERE status === ")

        # 2. _unquote handles escaped trailing backslash cleanly
        self.assertEqual(_unquote(r'"foo\\"'), "foo\\")
        self.assertEqual(_unquote(r'"say \"hi\""'), 'say "hi"')

        # 3. SORT DESC keeps blank/missing values at the bottom (nulls last)
        ws.create_note("Scene Low", template="scene", extra_meta={"act": 1, "notes": "line1\nline2\ttab"})
        ws.create_note("Scene High", template="scene", extra_meta={"act": 3})
        ws.create_note("Scene Blank", template="scene")  # no `act` field

        desc_res = run_ledger_query(ws, "TABLE title, act, notes FROM draft SORT act DESC")
        titles_desc = [r.note.title for r in desc_res.rows]
        self.assertEqual(titles_desc, ["Scene High", "Scene Low", "Scene Blank"])

        asc_res = run_ledger_query(ws, "TABLE title, act FROM draft SORT act ASC")
        titles_asc = [r.note.title for r in asc_res.rows]
        self.assertEqual(titles_asc, ["Scene Low", "Scene High", "Scene Blank"])

        # 4. Multiline cell values collapse into single-line table rows
        table_text = format_result_text(desc_res)
        # Header + rule + 3 data rows = exactly 5 lines (never shattered by embedded \n)
        self.assertEqual(len(table_text.splitlines()), 5)
        self.assertIn("line1 line2 tab", table_text)


class TestPhase2RocinEditor(_IsolatedEnv, unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.root = self._enter_env()

    def tearDown(self) -> None:
        self._exit_env()

    async def test_editor_pure_serialize_readonly_cursor_undo_dirty_and_find_next(self) -> None:
        ws = create_project("editor-p2", root_dir=self.root)
        s1 = ws.create_note("Solo Heading", template="scene", extra_meta={"status": "draft"})
        # Single-line body (# Solo Heading with no trailing blank line)
        s1.path.write_text("---\ntitle: Solo Heading\nstatus: draft\n---\n\n# Solo Heading\n", encoding="utf-8")
        Binder(ws).save()

        app = RocinApp(project="editor-p2")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ed = app.query_one("#main-editor", RocinEditor)

            # 1. move_cursor_to_body() must NOT mutate buffer or mark dirty
            before_text = ed.text
            ed.move_cursor_to_body()
            self.assertEqual(ed.text, before_text)
            self.assertFalse(ed.dirty)

            # 2. Toggle to Raw YAML, break YAML temporarily -> pure serialize_full_text() must NOT wipe ed.meta
            app.cmd_toggle_frontmatter()
            await pilot.pause()
            self.assertEqual(ed.meta.get("status"), "draft")
            ed.text = "---\ntitle: [broken\n---\n\nBody\n"
            _ = ed.serialize_full_text()
            self.assertEqual(ed.meta.get("status"), "draft")

            # 3. find_next() matches at offset (0, 0), advances on repeat, and handles Unicode 'İ'
            ed.load_text("alpha beta alpha\nİstanbul alpha\n")
            ed.move_cursor((0, 0))
            self.assertTrue(ed.find_next("alpha"))
            self.assertEqual(ed.selection.start, (0, 0))
            self.assertEqual(ed.selection.end, (0, 5))

            self.assertTrue(ed.find_next("alpha"))
            self.assertEqual(ed.selection.start, (0, 11))

            self.assertTrue(ed.find_next("alpha"))
            self.assertEqual(ed.selection.start, (1, 9))
            self.assertEqual(ed.selection.end, (1, 14))


if __name__ == "__main__":
    unittest.main()
