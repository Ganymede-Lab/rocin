"""Unit tests for rocin.core (frontmatter, workspace, binder, snapshots, compiler)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rocin.core import (
    Binder,
    Workspace,
    compile_manuscript,
    create_project,
    create_snapshot,
    diff_snapshot,
    dump_document,
    extract_tags,
    list_projects,
    list_snapshots,
    matches_where,
    parse_document,
    render_template,
    restore_snapshot,
)
from rocin.core.frontmatter import parse_where_clauses


class TestRocinCore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_extensible_yaml_roundtrip_and_where_filtering(self) -> None:
        raw = """---
title: "The Iron Gate"
date: 2026-11-27
status: draft
pov: Kaelen Vance
act: 2
tags: :scene :draft
custom_nested:
  mood: tense
  weather: frost
---

# The Iron Gate

Cold wind swept the battlements.
"""
        meta, body, has_fm = parse_document(raw)
        self.assertTrue(has_fm)
        self.assertEqual(meta["pov"], "Kaelen Vance")
        self.assertEqual(meta["act"], 2)
        self.assertEqual(meta["custom_nested"]["mood"], "tense")

        recombined = dump_document(meta, body)
        meta2, body2, _ = parse_document(recombined)
        self.assertEqual(meta2["pov"], "Kaelen Vance")
        self.assertEqual(meta2["custom_nested"]["weather"], "frost")
        self.assertEqual(body2.strip(), body.strip())

        self.assertTrue(matches_where(meta2, parse_where_clauses(["pov=kaelen vance", "act=2"])))
        self.assertTrue(matches_where(meta2, parse_where_clauses(["custom_nested.mood=tense"])))
        self.assertTrue(matches_where(meta2, parse_where_clauses(["tags=scene"])))
        self.assertFalse(matches_where(meta2, parse_where_clauses(["status=final"])))
        self.assertIn(":scene", extract_tags(recombined, meta=meta2))

    def test_render_template_single_pass_and_custom_vars(self) -> None:
        tpl = '---\ntitle: "{{TITLE}}"\ndate: {{DATE}}\npov: "{{POV}}"\n---\n# {{TITLE}}\n'
        rendered = render_template(
            tpl,
            title='Echo "One" {{DATE}}',
            date_str="2026-11-27",
            extra_vars={"POV": "Kaelen"},
        )
        self.assertIn(r'title: "Echo \"One\" {{DATE}}"', rendered)
        self.assertIn("date: 2026-11-27", rendered)
        self.assertIn('pov: "Kaelen"', rendered)

    def test_multi_project_binder_ordering_and_autodiscovery(self) -> None:
        ws = create_project("winter-crown", root_dir=self.root)
        self.assertEqual(list_projects(self.root), ["winter-crown"])

        s1 = ws.create_note("Prologue", template="scene", extra_meta={"pov": "Kaelen"})
        s2 = ws.create_note("The Watchtower", template="scene", extra_meta={"pov": "Mira"})

        binder = Binder(ws)
        # Auto-discovered both scenes into draft
        self.assertEqual(len(binder.draft), 2)

        ch1 = binder.add_folder("Chapter 1: Frost")
        binder.move_into_folder(binder.draft[0].id, ch1.id)
        binder.move_into_folder(binder.draft[0].id, ch1.id)
        # Reorder inside chapter without renaming files on disk
        first_scene_id = ch1.children[0].id
        second_scene_id = ch1.children[1].id
        self.assertTrue(binder.move_node(second_scene_id, "up"))

        reloaded = Binder(ws)
        flat = reloaded.flatten_draft_for_compile()
        self.assertEqual(flat[0][1], "Chapter 1: Frost")
        self.assertIsNone(flat[0][2])
        self.assertEqual(flat[1][2], s2.path)
        self.assertEqual(flat[2][2], s1.path)
        # Original files untouched
        self.assertTrue(s1.path.exists() and s2.path.exists())
        self.assertNotEqual(first_scene_id, second_scene_id)

        # Renaming a scene persists to YAML frontmatter & H1 across reloads
        self.assertTrue(reloaded.rename_node(second_scene_id, "The Northern Watch"))
        reloaded2 = Binder(ws)
        renamed_note = ws.load_note(s2.path)
        self.assertEqual(renamed_note.title, "The Northern Watch")
        self.assertIn("# The Northern Watch", renamed_note.body)
        self.assertEqual(reloaded2.draft[0].children[0].title, "The Northern Watch")

        # Removing a folder with promote_children preserves all child scenes
        folder_id = reloaded2.draft[0].id
        self.assertEqual(len(reloaded2.list_folders(exclude_subtree_of=folder_id)), 0)
        self.assertTrue(reloaded2.remove_node(folder_id, promote_children=True))
        self.assertEqual(len(reloaded2.draft), 2)

        # Safe trashing moves file to .trash/ instead of deleting permanently
        archived = ws.trash_note(s1.path)
        self.assertFalse(s1.path.exists())
        self.assertTrue(archived.exists())
        self.assertEqual(archived.parent.name, ".trash")

    def test_snapshots_diff_and_nondestructive_restore(self) -> None:
        ws = create_project("snap-book", root_dir=self.root)
        note = ws.create_note("Opening", template="scene")
        ws.save_note_text(note.path, note.content + "Version one prose.\n")

        snap = create_snapshot(ws, note.path, label="first-draft")
        ws.save_note_text(note.path, note.content + "Version two rewrite.\n")

        snaps = list_snapshots(ws, note.path)
        self.assertEqual(len(snaps), 1)
        diff = diff_snapshot(snap, note.path)
        self.assertIn("-Version one prose.", diff)
        self.assertIn("+Version two rewrite.", diff)

        backup = restore_snapshot(ws, snap, note.path)
        self.assertIn("Version one prose.", note.path.read_text(encoding="utf-8"))
        self.assertIn("Version two rewrite.", backup.path.read_text(encoding="utf-8"))
        self.assertEqual(len(list_snapshots(ws, note.path)), 2)

    def test_compile_markdown_and_smf_html(self) -> None:
        ws = create_project("compile-book", root_dir=self.root)
        s1 = ws.create_note("Scene A", template="scene")
        ws.save_note_text(s1.path, s1.content + "First paragraph with *italics* and **bold**.\n")
        s2 = ws.create_note("Scene B", template="scene")
        ws.save_note_text(s2.path, s2.content + "Second scene prose.\n")

        binder = Binder(ws)
        ch1 = binder.add_folder("Chapter One")
        for node in list(binder.draft):
            if node.node_type == "file":
                binder.move_into_folder(node.id, ch1.id)

        md_out = compile_manuscript(ws, fmt="markdown", title="Winter Crown", author="K. Kennedy")
        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("# Winter Crown", md_text)
        self.assertIn("## Chapter One", md_text)
        self.assertIn("* * *", md_text)
        self.assertNotIn("status: draft", md_text)

        html_out = compile_manuscript(ws, fmt="html", title="Winter Crown", author="K. Kennedy")
        html_text = html_out.read_text(encoding="utf-8")
        self.assertIn("<em>italics</em>", html_text)
        self.assertIn("<strong>bold</strong>", html_text)
        self.assertIn('class="scene-break"', html_text)

    def test_append_quick_ensures_newline_and_indents_multiline(self) -> None:
        ws = create_project("scratch-test", root_dir=self.root)
        # Simulate external edit (e.g., iPad Shortcut or manual edit) missing a trailing newline
        ws.scratchpad.write_text("# Scratchpad\n\n- **[2026-11-29 00:10]** external line without newline", encoding="utf-8")
        ws.append_quick("First line\nSecond line detail", tags=[":idea"])

        lines = ws.scratchpad.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[-3], "- **[2026-11-29 00:10]** external line without newline")
        self.assertTrue(lines[-2].startswith("- **["))
        self.assertIn("First line", lines[-2])
        self.assertEqual(lines[-1], "  Second line detail `:idea`")


if __name__ == "__main__":
    unittest.main(verbosity=2)
