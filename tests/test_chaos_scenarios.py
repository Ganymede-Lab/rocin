"""Simulated-writer chaos & niche edge-case regression tests for Rocin + Scribe."""

from __future__ import annotations

import asyncio
import os
import random
import tempfile
import threading
import unittest
from pathlib import Path

from rocin.core import (
    PRESET_QUERIES,
    Binder,
    apply_project_replace,
    compile_manuscript,
    compute_workspace_stats,
    create_demo_project,
    create_project,
    discover_custom_themes,
    discover_papyrus_presets,
    discover_query_presets,
    load_config,
    parse_document,
    render_preview_markdown,
    run_ledger_query,
)
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import TrashModal


class _IsolatedEnvMixin:
    def _enter_temp_root(self) -> Path:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_rocin_dir = os.environ.get("ROCIN_DIR")
        root = Path(self._tmp.name) / "Scribe"
        os.environ["ROCIN_DIR"] = str(root)
        return root

    def _exit_temp_root(self) -> None:
        if self._old_rocin_dir is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self._old_rocin_dir
        self._tmp.cleanup()


class CoreChaosTests(_IsolatedEnvMixin, unittest.TestCase):
    def setUp(self) -> None:
        self.root = self._enter_temp_root()

    def tearDown(self) -> None:
        self._exit_temp_root()

    def test_utf8_bom_and_leading_horizontal_rule_frontmatter(self) -> None:
        # UTF-8 BOM + CRLF should still detect YAML frontmatter cleanly
        bom_doc = '\ufeff---\r\ntitle: "BOM Scene"\r\nstatus: draft\r\n---\r\n\r\n# BOM Scene\r\n\r\nProse.\r\n'
        meta, body, has_fm = parse_document(bom_doc)
        self.assertTrue(has_fm)
        self.assertEqual(meta.get("title"), "BOM Scene")
        self.assertIn("Prose.", body)

        # Leading horizontal rule `---` in a non-frontmatter document must NOT swallow prose
        hr_doc = "---\n\nThis note has NO frontmatter, just a horizontal rule!\n\n---\n\nSecond section.\n"
        hr_meta, hr_body, hr_has_fm = parse_document(hr_doc)
        self.assertFalse(hr_has_fm)
        self.assertEqual(hr_meta, {})
        self.assertIn("This note has NO frontmatter", hr_body)
        self.assertIn("Second section.", hr_body)

        # Comments-only frontmatter block remains valid empty frontmatter
        comment_fm = "---\n# just a comment\n---\n\nBody text.\n"
        c_meta, c_body, c_has_fm = parse_document(comment_fm)
        self.assertTrue(c_has_fm)
        self.assertEqual(c_meta, {})
        self.assertIn("Body text.", c_body)

    def test_project_replace_survives_readonly_file_and_reports_error(self) -> None:
        ws = create_project("replace-ro", root_dir=self.root)
        writable = ws.create_note("Writable Scene", template="scene")
        ws.save_note_text(writable.path, writable.content + "\nMATCH_TOKEN\n")

        ro_dir = ws.draft_dir / "locked-dir"
        ro_dir.mkdir(exist_ok=True)
        ro_file = ro_dir / "locked.md"
        ro_file.write_text("---\ntitle: Locked\n---\n\nMATCH_TOKEN\n", encoding="utf-8")
        os.chmod(ro_dir, 0o555)
        try:
            summary = apply_project_replace(ws, "MATCH_TOKEN", "UPDATED_TOKEN", create_snapshots=False)
        finally:
            os.chmod(ro_dir, 0o755)

        self.assertEqual(summary.files_changed, 1)
        self.assertEqual(summary.replacements, 1)
        self.assertEqual(len(summary.errors), 1)
        self.assertIn("UPDATED_TOKEN", writable.path.read_text(encoding="utf-8"))

    def test_overlong_project_name_rejected_cleanly(self) -> None:
        with self.assertRaises(ValueError):
            create_project("a" * 300, root_dir=self.root)

    def test_binder_folder_cycle_prevented(self) -> None:
        ws = create_project("cycle-test", root_dir=self.root)
        binder = Binder(ws)
        parent = binder.add_folder("Part I")
        child = binder.add_folder("Chapter 1", parent_id=parent.id)
        self.assertFalse(binder.move_into_folder(parent.id, child.id))
        binder.save()
        self.assertIsNotNone(binder.find_node(parent.id))
        self.assertIsNotNone(binder.find_node(child.id))

    def test_concurrent_quick_capture_and_corrupt_trash_manifest(self) -> None:
        ws = create_project("race-book", root_dir=self.root)
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                for j in range(10):
                    ws.append_quick(f"Thread {idx} item {j}", tags=[f":t{idx}"])
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        lines = [ln for ln in ws.scratchpad.read_text(encoding="utf-8").splitlines() if ln.startswith("- **[")]
        self.assertEqual(len(lines), 40)

        # Corrupt .trash/manifest.yaml should still allow listing & restoring trashed files
        n = ws.create_note("Recoverable", template="scene")
        ws.trash_note(n.path, in_draft_binder=True)
        ws.trash_manifest_path.write_text("items: [broken\n", encoding="utf-8")
        items = ws.list_trash()
        self.assertEqual(len(items), 1)
        restored = ws.restore_trashed_note(items[0].trashed_name)
        self.assertTrue(restored.exists())

    def test_half_typed_ledger_preview_and_nasty_yaml_types(self) -> None:
        ws = create_project("preview-edge", root_dir=self.root)
        weird = ws.draft_dir / "weird.md"
        weird.write_text(
            "---\n"
            "title: 999\n"
            "status: null\n"
            "count: 42\n"
            "date: 2026-12-19\n"
            "tags: [123, true, null]\n"
            "nested:\n  a: 1\n"
            "---\n\n# Body\n\nEmoji 🚀🔥 العربية 中文\n",
            encoding="utf-8",
        )
        n = ws.create_note('Pipe | "Quote"', template="scene", extra_meta={"count": "forty-two"})
        # Should never crash on mixed-type sorts, compile, stats, or half-typed ledger fences
        run_ledger_query(ws, "TABLE title, count, status, date FROM * SORT count DESC")
        compute_workspace_stats(ws)
        compile_manuscript(ws, fmt="markdown")
        for sample in [
            "```ledger\n\n```",
            '```ledger\nTABLE title FROM draft WHERE status = "\n```',
            "```ledger\nTABLE title FROM * LIMIT -5\n```",
        ]:
            out = render_preview_markdown(ws, f"---\ntitle: t\n---\n\n{sample}\n", context_note=n)
            self.assertIsInstance(out, str)


class TuiChaosTests(_IsolatedEnvMixin, unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.root = self._enter_temp_root()

    def tearDown(self) -> None:
        self._exit_temp_root()

    async def test_dirty_project_switch_saves_and_clears_reference_pane(self) -> None:
        ws1 = create_project("book-one", root_dir=self.root)
        ws2 = create_project("book-two", root_dir=self.root)
        s1 = ws1.create_note("Chapter One", template="scene")
        r1 = ws1.create_note("Hero Bio", template="character")
        ws2.create_note("Book Two Scene", template="scene")
        Binder(ws1).save()
        Binder(ws2).save()

        app = RocinApp(project="book-one")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            app._open_in_reference(r1.path)
            await pilot.pause()

            main_ed = app.query_one("#main-editor", RocinEditor)
            ref_ed = app.query_one("#reference-editor", RocinEditor)
            main_ed.insert("\nUNSAVED_MAIN_PROSE_42\n")
            ref_ed.insert("\nUNSAVED_REF_PROSE_42\n")
            app.cmd_toggle_preview()
            main_ed.insert("typing right before switch")

            # Switching projects mid-edit with preview timer pending must save both panes cleanly
            app._switch_to_project(proj="book-two")
            await pilot.pause()

            self.assertIn("UNSAVED_MAIN_PROSE_42", s1.path.read_text(encoding="utf-8"))
            self.assertIn("UNSAVED_REF_PROSE_42", r1.path.read_text(encoding="utf-8"))
            # Reference pane must NOT still point to book-one's file
            self.assertIsNone(app.query_one("#reference-editor", RocinEditor).file_path)

            # Immediate exit while a preview timer is freshly queued (simulated disconnect)
            app.query_one("#main-editor", RocinEditor).insert("\nquick burst before quit\n")
            app.cmd_toggle_preview()
        await asyncio.sleep(0.05)

    async def test_dual_pane_same_file_immediate_sync_on_save(self) -> None:
        ws = create_project("dual-sync", root_dir=self.root)
        s1 = ws.create_note("Shared Scene", template="scene")
        Binder(ws).save()

        app = RocinApp(project="dual-sync")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            app._open_in_reference(s1.path)
            await pilot.pause()

            main_ed = app.query_one("#main-editor", RocinEditor)
            ref_ed = app.query_one("#reference-editor", RocinEditor)
            main_ed.insert("\nSYNCED_FROM_MAIN\n")
            self.assertTrue(app._save_editor(main_ed, force=False))
            await pilot.pause()
            # Clean reference pane should reload immediately without waiting for autosave tick
            self.assertIn("SYNCED_FROM_MAIN", ref_ed.text)

    async def test_readonly_save_and_vanished_file_do_not_crash_tui(self) -> None:
        ws = create_project("ro-tui", root_dir=self.root)
        ro_dir = ws.draft_dir / "ro-sub"
        ro_dir.mkdir(exist_ok=True)
        ro_file = ro_dir / "locked.md"
        ro_file.write_text("# Locked\n\nOriginal\n", encoding="utf-8")
        Binder(ws).save()

        app = RocinApp(project="ro-tui")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            app._open_in_main(ro_file)
            await pilot.pause()
            ed = app.query_one("#main-editor", RocinEditor)
            os.chmod(ro_dir, 0o555)
            try:
                ed.insert("\nAttempted edit\n")
                self.assertFalse(app._save_editor(ed, force=True))
                self.assertTrue(ed.dirty)
                # Explicit Ctrl-K S should also stay alive and keep dirty state
                app.cmd_save_active()
                self.assertTrue(ed.dirty)
            finally:
                os.chmod(ro_dir, 0o755)

            # Delete file externally while open, verify autosave & dialogs survive
            ro_file.unlink()
            app._autosave_tick()
            app.cmd_properties_dialog()
            await pilot.pause()

    async def test_poisoned_config_binder_and_extensibility_startup(self) -> None:
        ws = create_project("poisoned", root_dir=self.root)
        ws.create_note("Good Scene", template="scene")
        (self.root / "config.yaml").write_text(
            "theme: 12345\nword_goal: bad\nrecent_projects: not-a-list\n",
            encoding="utf-8",
        )
        (ws.base_dir / "binder.yaml").write_text("version: 'x'\nnodes: 'nope'\n", encoding="utf-8")
        (ws.base_dir / "queries.yaml").write_text("queries: 42\n", encoding="utf-8")
        (ws.base_dir / "schemas").mkdir(exist_ok=True)
        (ws.base_dir / "schemas" / "presets.yaml").write_text("- bad\n", encoding="utf-8")
        (ws.base_dir / "themes").mkdir(exist_ok=True)
        (ws.base_dir / "themes" / "broken.yaml").write_text("::::\n  - [unclosed\n", encoding="utf-8")

        load_config(self.root)
        discover_query_presets(ws, [(lbl, q) for _, lbl, q in PRESET_QUERIES])
        discover_papyrus_presets(ws)
        discover_custom_themes(ws)

        app = RocinApp(project="poisoned")
        async with app.run_test(size=(100, 32)) as pilot:
            await pilot.pause()
            self.assertIsNotNone(app.query_one("#main-editor", RocinEditor).file_path)

    async def test_external_truncation_conflict_and_raw_yaml_toggle_preserves_prose(self) -> None:
        ws = create_project("cloud-toggle", root_dir=self.root)
        s1 = ws.create_note("Long Scene", template="scene")
        long_body = "\n".join(f"Line {i}" for i in range(80))
        ws.save_note_text(s1.path, s1.content + "\n" + long_body + "\n")
        Binder(ws).save()

        app = RocinApp(project="cloud-toggle")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ed = app.query_one("#main-editor", RocinEditor)
            ed.cursor_location = (60, 3)

            # External cloud sync shrinks file far below cursor row
            s1.path.write_text("---\ntitle: Long Scene\n---\n\nTiny.\n", encoding="utf-8")
            st = s1.path.stat()
            os.utime(s1.path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
            app._autosave_tick()
            await pilot.pause()
            self.assertIn("Tiny.", ed.text)

            # Toggle Raw YAML -> corrupt YAML -> toggle back to Clean Prose without losing prose
            app.cmd_toggle_frontmatter()
            await pilot.pause()
            ed.text = "---\ntitle: [unclosed\nbad: : :\n---\n\nPRECIOUS_PROSE\n"
            app.cmd_toggle_frontmatter()
            await pilot.pause()
            self.assertIn("PRECIOUS_PROSE", ed.serialize_full_text())

            # Unclosed frontmatter fence toggle must also preserve prose
            app.cmd_toggle_frontmatter()
            await pilot.pause()
            ed.text = "---\ntitle: No closing fence\n\nSTILL_HERE\n"
            app.cmd_toggle_frontmatter()
            await pilot.pause()
            self.assertIn("STILL_HERE", ed.serialize_full_text())

    async def test_trash_modal_vanished_item_and_tiny_terminal_chord_fuzz(self) -> None:
        create_demo_project(root_dir=self.root)
        ws = create_project("trash-race", root_dir=self.root)
        n = ws.create_note("Doomed Scene", template="scene")
        Binder(ws).save()
        trashed = ws.trash_note(n.path, in_draft_binder=True)

        # TrashModal [R] when file vanished externally
        app = RocinApp(project="trash-race")
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            app.cmd_trash_dialog()
            await pilot.pause()
            self.assertIsInstance(app.screen, TrashModal)
            trashed.unlink()
            await pilot.press("r")
            await pilot.pause()

        # Deterministic randomized chord fuzz on tiny 44x15 terminal
        rng = random.Random(20261219)
        chords = [
            ("ctrl+j",),
            ("f2",),
            ("f3",),
            ("f4",),
            ("ctrl+o", "b"),
            ("ctrl+o", "r"),
            ("ctrl+o", "m"),
            ("ctrl+o", "y"),
            ("ctrl+o", "f"),
            ("ctrl+o", "t"),
            ("ctrl+o", "z"),
            ("ctrl+q", "o"),
            ("ctrl+q", "a"),
            ("ctrl+q", "d"),
            ("ctrl+k", "y"),
            ("ctrl+k", "t"),
            ("ctrl+k", "z"),  # invalid chord
            ("ctrl+k", "s"),
        ]
        fuzz_app = RocinApp(project="la-mancha")
        async with fuzz_app.run_test(size=(44, 15)) as pilot:
            await pilot.pause()
            for _ in range(35):
                for key in rng.choice(chords):
                    await pilot.press(key)
                await pilot.pause()
                while len(fuzz_app.screen_stack) > 1:
                    await pilot.press("escape")
                    await pilot.pause()


if __name__ == "__main__":
    unittest.main()
