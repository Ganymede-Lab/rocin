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
            await pilot.pause()
            self.assertTrue(app.query_one("#binder-tree").has_focus)
            self.assertTrue(app.query_one("#binder-pane").has_class("pane-active"))
            self.assertIn("[BINDER]", str(app.query_one("#status-bar").render()))
            self.assertIn("● BINDER", str(app.query_one("#binder-header").render()))
            await pilot.press("escape")
            await pilot.pause()
            self.assertTrue(editor.has_focus)
            self.assertTrue(app.query_one("#editor-shell").has_class("pane-active"))
            self.assertIn("[PAPYRUS]", str(app.query_one("#status-bar").render()))
            await pilot.press("f2")
            await pilot.pause()
            self.assertTrue(app.query_one("#binder-tree").has_focus)
            await pilot.press("ctrl+q", "v")
            await pilot.pause()
            self.assertTrue(app.query_one("#reference-editor").has_focus)
            self.assertTrue(app.query_one("#reference-pane").has_class("pane-active"))
            self.assertIn("[REF]", str(app.query_one("#status-bar").render()))
            self.assertIn("● REF", str(app.query_one("#reference-header").render()))
            await pilot.press("ctrl+q", "e")
            await pilot.pause()
            self.assertTrue(editor.has_focus)

            # Ctrl-L repeats search across multiple occurrences
            editor.load_text("# Scene\n\nwolf howling.\nAnother wolf appears.\n")
            editor.move_cursor((0, 0))
            app.last_search = "wolf"
            await pilot.press("ctrl+l")
            first_sel = editor.selection
            await pilot.press("ctrl+l")
            second_sel = editor.selection
            self.assertNotEqual(first_sel, second_sel)

            # move_cursor_to_body lands below leading # Heading
            editor.load_text("# Dawning Era\n\n")
            editor.move_cursor((0, 0))
            editor.move_cursor_to_body()
            self.assertGreaterEqual(editor.cursor_location[0], 1)

            # QuickOpenModal forwards Down arrow from search input to ListView
            self.ws.create_note("Second Note", template="scene")
            await pilot.press("ctrl+q", "p")
            await pilot.pause()
            modal = app.screen
            lv = modal.query_one("#qo-list")
            self.assertEqual(lv.index, 0)
            await pilot.press("down")
            self.assertEqual(lv.index, 1)
            await pilot.press("escape")

            # NewNoteModal parses quoted YAML values (pov="Kaelen Vance")
            await pilot.press("ctrl+k", "n")
            await pilot.pause()
            nn = app.screen
            nn.query_one("#nn-title").value = "Quoted POV Scene"
            nn.query_one("#nn-yaml").value = 'pov="Kaelen Vance" status=revised'
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(editor.meta.get("pov"), "Kaelen Vance")
            self.assertEqual(editor.meta.get("status"), "revised")
            self.assertGreaterEqual(editor.cursor_location[0], 1)

    async def test_external_mtime_guard_and_manuscript_word_count(self) -> None:
        from rocin.core import list_snapshots

        s2 = self.ws.create_note("Chapter Two Scene", template="scene")
        self.ws.save_note_text(s2.path, s2.content + "One two three four five.\n")

        app = RocinApp(project="pilot-book")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            editor = app.query_one("#main-editor", RocinEditor)

            # Status bar displays both scene word count and total Draft word count (scene / total)
            status_text = str(app.query_one("#status-bar").render())
            self.assertIn("/", status_text)

            # Case 1: External disk change while editor is clean -> auto-reloads cleanly
            cur_path = editor.file_path
            assert cur_path is not None
            old_ns = editor.loaded_mtime_ns
            assert old_ns is not None
            external_text = cur_path.read_text(encoding="utf-8") + "Synced from iPad.\n"
            cur_path.write_text(external_text, encoding="utf-8")
            os.utime(cur_path, ns=(old_ns + 5_000_000_000, old_ns + 5_000_000_000))
            app._autosave_tick()
            self.assertIn("Synced from iPad.", editor.text)
            self.assertFalse(editor.dirty)

            # Case 2: External disk change while editor is dirty -> does NOT silently overwrite,
            # backs up external disk version to .snapshots/, and flags !CONFLICT
            editor.insert("\nLocal unsaved edit.\n")
            self.assertTrue(editor.dirty)
            disk_before = cur_path.read_text(encoding="utf-8") + "Concurrent remote line.\n"
            cur_path.write_text(disk_before, encoding="utf-8")
            prev_ns = editor.loaded_mtime_ns
            assert prev_ns is not None
            os.utime(cur_path, ns=(prev_ns + 10_000_000_000, prev_ns + 10_000_000_000))

            app._autosave_tick()
            # Disk still has remote line (autosave refused to overwrite!)
            self.assertIn("Concurrent remote line.", cur_path.read_text(encoding="utf-8"))
            self.assertIsNotNone(editor.conflict_mtime_ns)
            snaps = list_snapshots(self.ws, cur_path)
            self.assertTrue(any("external-conflict" in s.label for s in snaps))

            # Explicit Ctrl-K S force-saves user's buffer while external version remains in .snapshots/
            await pilot.press("ctrl+k", "s")
            self.assertIsNone(editor.conflict_mtime_ns)
            self.assertIn("Local unsaved edit.", cur_path.read_text(encoding="utf-8"))

    async def test_modal_labels_inline_template_validation_and_quick_open_highlight(self) -> None:
        from rocin.tui.modals import CompileModal, NewNoteModal, QuickOpenModal

        app = RocinApp(project="pilot-book")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            editor = app.query_one("#main-editor", RocinEditor)

            # Open NewNoteModal: verify persistent field labels above all 4 inputs
            await pilot.press("ctrl+k", "n")
            await pilot.pause()
            nn = app.screen
            self.assertIsInstance(nn, NewNoteModal)
            labels = list(nn.query(".field-label"))
            self.assertEqual(len(labels), 5)

            # Misspelling 'character' as 'charachter' keeps modal open, preserves form values,
            # focuses #nn-template, and suggests 'character' inline
            nn.query_one("#nn-title").value = "Kaelen Vance"
            nn.query_one("#nn-template").value = "charachter"
            nn.query_one("#nn-tags").value = ":hero"
            await pilot.press("enter")
            await pilot.pause()

            # Still on NewNoteModal — input not lost!
            self.assertIs(app.screen, nn)
            self.assertEqual(nn.query_one("#nn-title").value, "Kaelen Vance")
            self.assertEqual(nn.query_one("#nn-tags").value, ":hero")
            self.assertTrue(nn.query_one("#nn-template").has_focus)
            err_widget = nn.query_one("#nn-error")
            self.assertFalse(err_widget.has_class("hidden"))
            self.assertIn("did you mean 'character'", str(err_widget.render()))

            # Pressing Down arrow accepts the suggested template 'character' and clears error
            await pilot.press("down")
            await pilot.pause()
            self.assertEqual(nn.query_one("#nn-template").value, "character")
            self.assertTrue(err_widget.has_class("hidden"))

            # Pressing Down again cycles to the next template, Up returns to 'character'
            await pilot.press("down")
            await pilot.pause()
            self.assertNotEqual(nn.query_one("#nn-template").value, "character")
            await pilot.press("up")
            await pilot.pause()
            self.assertEqual(nn.query_one("#nn-template").value, "character")

            # Pressing Enter now creates the character sheet cleanly
            await pilot.press("enter")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, NewNoteModal)
            self.assertEqual(editor.meta.get("type"), "character")
            self.assertEqual(editor.meta.get("name"), "Kaelen Vance")

            # QuickOpenModal: filtering keeps item 0 visibly highlighted (ListItem.highlighted == True)
            await pilot.press("ctrl+q", "p")
            await pilot.pause()
            qo = app.screen
            self.assertIsInstance(qo, QuickOpenModal)
            self.assertEqual(len(list(qo.query(".field-label"))), 1)
            qo.query_one("#qo-input").value = "Kaelen"
            await pilot.pause()
            lv = qo.query_one("#qo-list")
            self.assertEqual(lv.index, 0)
            self.assertGreaterEqual(len(lv.children), 1)
            self.assertTrue(lv.children[0].highlighted)
            await pilot.press("escape")
            await pilot.pause()

            # CompileModal: has labels and cycles formats with Down/Up
            await pilot.press("ctrl+k", "c")
            await pilot.pause()
            cm = app.screen
            self.assertIsInstance(cm, CompileModal)
            self.assertEqual(len(list(cm.query(".field-label"))), 3)
            self.assertEqual(cm.query_one("#cmp-fmt").value, "markdown")
            await pilot.press("down")
            await pilot.pause()
            self.assertEqual(cm.query_one("#cmp-fmt").value, "html")
            # Pressing Enter compiles HTML and stays open with [O] Open / [R] Reveal options
            await pilot.press("enter")
            await pilot.pause()
            self.assertIs(app.screen, cm)
            self.assertIsNotNone(cm._compiled_path)
            assert cm._compiled_path is not None
            self.assertTrue(cm._compiled_path.exists())
            self.assertFalse(cm.query_one("#cmp-success").has_class("hidden"))
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(app._last_compiled_path, cm._compiled_path)
            self.assertIn("click bar to open", str(app.query_one("#message-bar").render()))

    async def test_fish_shell_autocomplete_and_custom_papyrus_type_creation(self) -> None:
        from rocin.core import resolve_schema_for_note
        from rocin.tui.modals import NewNoteModal, NewPapyrusTypeModal

        app = RocinApp(project="pilot-book")
        async with app.run_test(size=(120, 44)) as pilot:
            await pilot.pause()
            editor = app.query_one("#main-editor", RocinEditor)

            # 1. Fish-shell ghost autocomplete: type 'ch' in Papyrus Type, press Right -> 'character',
            # while Tab remains dedicated to moving to the next field (#nn-tags)
            await pilot.press("ctrl+k", "n")
            await pilot.pause()
            nn = app.screen
            self.assertIsInstance(nn, NewNoteModal)
            tpl_inp = nn.query_one("#nn-template")
            tpl_inp.focus()
            tpl_inp.value = ""
            await pilot.pause()
            await pilot.press("c", "h")
            await pilot.pause()
            self.assertIn("character", str(nn.query_one("#nn-type-strip").render()))
            await pilot.press("right")
            await pilot.pause()
            self.assertEqual(tpl_inp.value, "character")
            self.assertIn("[character]", str(nn.query_one("#nn-type-strip").render()))

            # Tab still navigates to the next field (#nn-window) without interfering with autocomplete
            await pilot.press("tab")
            await pilot.pause()
            self.assertTrue(nn.query_one("#nn-window").has_focus)

            # 2. Brand-new custom Papyrus type ('location') via Ctrl-N preserves title and creates
            # both project template + matching YAML UI schema
            nn.query_one("#nn-title").value = "Sunken Spire"
            tpl_inp.focus()
            tpl_inp.value = "location"
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIs(app.screen, nn)
            self.assertIn("Ctrl-N", str(nn.query_one("#nn-error").render()))

            # Press Ctrl-N -> opens NewPapyrusTypeModal pre-filled with 'location'
            await pilot.press("ctrl+n")
            await pilot.pause()
            npt = app.screen
            self.assertIsInstance(npt, NewPapyrusTypeModal)
            self.assertEqual(npt.query_one("#npt-name").value, "location")
            self.assertEqual(npt.query_one("#npt-scope").value, "project")
            npt.query_one("#npt-fields").value = "region, climate"
            await pilot.press("enter")
            await pilot.pause()

            # Returned to NewNoteModal with 'location' selected & title preserved
            self.assertIs(app.screen, nn)
            self.assertEqual(nn.query_one("#nn-title").value, "Sunken Spire")
            self.assertEqual(nn.query_one("#nn-template").value, "location")
            self.assertIn("[location]", str(nn.query_one("#nn-type-strip").render()))
            self.assertTrue((self.ws.templates_dir / "location.md").exists())
            self.assertTrue((self.ws.base_dir / "schemas" / "location.yaml").exists())

            # Press Enter -> creates the new 'location' note and resolves its custom schema
            await pilot.press("enter")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, NewNoteModal)
            self.assertEqual(editor.meta.get("type"), "location")
            self.assertIn("region", editor.meta)
            self.assertIn("climate", editor.meta)
            assert editor.file_path is not None
            created_note = self.ws.load_note(editor.file_path)
            schema = resolve_schema_for_note(self.ws, created_note)
            self.assertEqual(schema.origin, "project")
            self.assertIn("region", schema.field_map())
            self.assertIn("climate", schema.field_map())

    async def test_live_papyrus_header_strip_progress_and_toggle(self) -> None:
        self.ws.update_note_fields(
            self.scene.path,
            {"word_goal": 20, "status": "revise", "tension": 4},
        )
        app = RocinApp(project="pilot-book")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            hud = app.query_one("#papyrus-hud")
            hud_fields = app.query_one("#papyrus-hud-fields")
            editor = app.query_one("#main-editor", RocinEditor)

            # Visible by default on scenes with live YAML widgets + progress bar
            self.assertFalse(hud.has_class("hidden"))
            initial_hud = str(hud_fields.render())
            self.assertIn("Status: revise", initial_hud)
            self.assertIn("POV Character: Kaelen Vance", initial_hud)
            self.assertIn("★★★★☆", initial_hud)
            self.assertIn("Word Goal [", initial_hud)

            # Typing more prose updates the live Word Goal progress bar immediately
            editor.insert("\none two three four five six seven eight nine ten eleven twelve.\n")
            await pilot.pause()
            updated_hud = str(hud_fields.render())
            self.assertIn("100%", updated_hud)

            # Ctrl-O Y toggles Papyrus YAML Strip OFF and ON
            await pilot.press("ctrl+o", "y")
            await pilot.pause()
            self.assertFalse(app.show_papyrus_hud)
            self.assertTrue(hud.has_class("hidden"))

            await pilot.press("ctrl+o", "y")
            await pilot.pause()
            self.assertTrue(app.show_papyrus_hud)
            self.assertFalse(hud.has_class("hidden"))

            # Zen Mode hides the HUD and restores it cleanly on exit
            await pilot.press("ctrl+o", "z")
            await pilot.pause()
            self.assertTrue(hud.has_class("hidden"))
            await pilot.press("ctrl+o", "z")
            await pilot.pause()
            self.assertFalse(hud.has_class("hidden"))

    async def test_quick_scratch_reloads_dirty_main_scratchpad_without_conflict(self) -> None:
        ws = create_project("scratch-tui", root_dir=self.root)
        app = RocinApp(project="scratch-tui")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            editor = app.query_one("#main-editor", RocinEditor)
            app._open_in_main(ws.scratchpad)
            await pilot.pause()

            # Simulate typing in scratchpad without saving yet (no trailing newline)
            editor.jump_bottom()
            editor.insert("Manual unsaved line")
            await pilot.pause()
            self.assertTrue(editor.dirty)

            # Trigger Ctrl-Q S quick capture while scratchpad is open and dirty in main pane
            await pilot.press("ctrl+q", "s")
            await pilot.pause()
            prompt_input = app.screen.query_one("#prompt-input")
            prompt_input.value = "Captured via Ctrl-Q S"
            await pilot.press("enter")
            await pilot.pause()

            # Both unsaved typing and quick capture exist cleanly on separate lines, with no conflict
            self.assertFalse(editor.dirty)
            self.assertIsNone(editor.conflict_mtime_ns)
            text = editor.text
            self.assertIn("Manual unsaved line\n- **[", text)
            self.assertIn("Captured via Ctrl-Q S", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
