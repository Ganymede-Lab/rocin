"""Tests for YAML-driven Papyrus Pop-up Windows (spec resolution, security allowlist, and TUI)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from rocin.core import (
    PapyrusActionSpec,
    create_project,
    execute_papyrus_action,
    list_snapshots,
    resolve_papyrus_deck,
)
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor


class TestPapyrusCoreAndSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.ws = create_project("papyrus-book", root_dir=self.root)
        self.char = self.ws.create_note("Kaelen Vance", template="character")
        self.scene = self.ws.create_note(
            "Dawning Era",
            template="scene",
            extra_meta={"pov": "Kaelen Vance", "status": "draft"},
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_note_frontmatter_papyrus_overrides_defaults_and_blocks_disallowed_actions(self) -> None:
        custom_papyrus = {
            "title": "Bespoke Scene Window",
            "widgets": [
                {"type": "select", "field": "status", "options": ["draft", "revise", "final"]},
                {
                    "type": "table",
                    "label": "POV Scenes",
                    "query": 'TABLE title, status FROM draft WHERE pov = "{{this.pov}}"',
                    "on_select": "open_reference",
                },
            ],
            "actions": [
                {"key": "1", "label": "Bad Shell", "action": "exec_shell", "cmd": "rm -rf /"},
                {"key": "2", "label": "Safe Insert", "action": "insert_snippet", "text": "\n> Epigraph ({{this.pov}})\n"},
            ],
        }
        self.ws.update_note_fields(self.scene.path, {"papyrus": custom_papyrus})
        note = self.ws.load_note(self.scene.path)
        deck = resolve_papyrus_deck(self.ws, note)

        self.assertEqual(deck.source, "note")
        self.assertEqual(deck.title, "Bespoke Scene Window")
        self.assertEqual(len(deck.widgets), 1)
        self.assertEqual(len(deck.tables), 1)
        self.assertEqual(deck.tables[0].on_select, "open_reference")
        # Disallowed `exec_shell` action must be filtered out completely
        self.assertEqual(len(deck.actions), 1)
        self.assertEqual(deck.actions[0].action, "insert_snippet")

        # Direct execution of disallowed action is also blocked
        blocked = execute_papyrus_action(
            self.ws,
            note,
            dict(note.meta),
            PapyrusActionSpec(key="9", label="Evil", action="eval_python", params={"code": "1+1"}),
        )
        self.assertIn("Blocked", blocked.message)

        # Safe snippet interpolates {{this.pov}}
        res = execute_papyrus_action(self.ws, note, dict(note.meta), deck.actions[0])
        self.assertEqual(res.insert_text, "\n> Epigraph (Kaelen Vance)\n")

    def test_custom_papyrus_type_schema_resolves_shorthand_widgets_and_snapshot_tag(self) -> None:
        self.ws.create_papyrus_type("vehicles", fields=["drive", "class"], scope="project")
        veh = self.ws.create_note("Ramdeck", template="vehicles")
        deck = resolve_papyrus_deck(self.ws, veh)

        self.assertEqual(deck.source, "schema")
        widget_names = [w.name for w in deck.widgets]
        self.assertIn("status", widget_names)
        self.assertIn("drive", widget_names)
        self.assertIn("class", widget_names)
        status_widget = next(w for w in deck.widgets if w.name == "status")
        self.assertEqual(status_widget.widget, "select")

        snap_action = next(a for a in deck.actions if a.action == "snapshot")
        res = execute_papyrus_action(self.ws, veh, dict(veh.meta), snap_action, widget_specs=deck.widgets)
        self.assertIn("Snapshot saved", res.message)
        snaps = list_snapshots(self.ws, veh.path)
        self.assertTrue(any("deck" in s.label for s in snaps))

    def test_primary_decks_resolution_precedence_and_legacy_windows_fallback(self) -> None:
        from rocin.core import (
            format_papyrus_hud_fields,
            resolve_papyrus_decks,
            resolve_papyrus_windows,
            resolve_schema_for_note,
        )

        # 1. Canonical `papyrus.decks:` resolves primary decks and Header Strip inline widgets
        self.ws.update_note_fields(
            self.scene.path,
            {
                "revision_passes": 2,
                "papyrus": {
                    "pinned": ["status", "revision_passes"],
                    "decks": [
                        {
                            "title": "Primary Scene Deck",
                            "widgets": [
                                "status",
                                {
                                    "field": "revision_passes",
                                    "type": "progress",
                                    "label": "Passes",
                                    "mode": "value",
                                    "max": 3,
                                },
                            ],
                        },
                        {"title": "Secondary Research Deck", "widgets": ["pov"]},
                    ],
                },
            },
        )
        fresh = self.ws.load_note(self.scene.path)
        decks = resolve_papyrus_decks(self.ws, fresh)
        self.assertEqual([d.title for d in decks], ["Primary Scene Deck", "Secondary Research Deck"])
        self.assertEqual(resolve_papyrus_deck(self.ws, fresh).title, "Primary Scene Deck")
        # Legacy alias returns identical result
        self.assertEqual([d.title for d in resolve_papyrus_windows(self.ws, fresh)], [d.title for d in decks])
        # Header Strip resolves inline progress widget from `papyrus.decks:`
        schema = resolve_schema_for_note(self.ws, fresh)
        hud = format_papyrus_hud_fields(schema, fresh.meta, word_count=fresh.word_count)
        self.assertIn("Passes", hud)
        self.assertIn("2/3", hud)

        # 2. When both `papyrus.decks:` and legacy `papyrus.windows:` exist, `papyrus.decks:` wins
        self.ws.update_note_fields(
            self.scene.path,
            {
                "papyrus": {
                    "decks": [{"title": "Canonical Deck Wins", "widgets": ["status"]}],
                    "windows": [{"title": "Legacy Window Ignored", "widgets": ["pov"]}],
                }
            },
        )
        both = self.ws.load_note(self.scene.path)
        self.assertEqual([d.title for d in resolve_papyrus_decks(self.ws, both)], ["Canonical Deck Wins"])

        # 3. Legacy `papyrus.windows:` alone remains supported as a silent fallback
        self.ws.update_note_fields(
            self.scene.path,
            {
                "papyrus": {
                    "windows": [
                        {"title": "Legacy Alpha", "widgets": ["status"]},
                        {"title": "Legacy Beta", "widgets": ["pov"]},
                    ]
                }
            },
        )
        legacy = self.ws.load_note(self.scene.path)
        self.assertEqual([d.title for d in resolve_papyrus_decks(self.ws, legacy)], ["Legacy Alpha", "Legacy Beta"])

    def test_multi_window_frontmatter_and_research_hub_preset(self) -> None:
        from rocin.core import build_papyrus_preset, resolve_papyrus_windows

        preset = build_papyrus_preset("research-hub")
        self.assertIsNotNone(preset)
        assert preset is not None
        self.assertEqual(preset["title"], "Research Hub")
        self.assertEqual(len(preset["tables"]), 2)
        self.assertEqual(preset["tables"][0]["on_select"], "open_reference")
        self.assertEqual(preset["tables"][1]["on_select"], "insert_link")

        # Multi-window frontmatter spec resolves multiple switchable windows
        self.ws.update_note_fields(
            self.scene.path,
            {
                "papyrus": {
                    "windows": [
                        {"title": "Drafting Window", "widgets": ["status", "word_goal"]},
                        {"title": "Research Window", "widgets": ["pov"], "tables": preset["tables"]},
                    ]
                }
            },
        )
        fresh = self.ws.load_note(self.scene.path)
        windows = resolve_papyrus_windows(self.ws, fresh)
        self.assertEqual(len(windows), 2)
        self.assertEqual(windows[0].title, "Drafting Window")
        self.assertEqual(windows[1].title, "Research Window")
        self.assertEqual(windows[1].tables[1].on_select, "insert_link")


class TestPapyrusDeckTUI(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

        self.ws = create_project("deck-tui", root_dir=self.root)
        self.char = self.ws.create_note("Kaelen Vance", template="character")
        self.scene = self.ws.create_note(
            "First Watch",
            template="scene",
            extra_meta={"pov": "Kaelen Vance", "status": "draft"},
        )

    def tearDown(self) -> None:
        if self.old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self.old_rocin
        self.tmp.cleanup()

    async def test_papyrus_deck_widgets_batch_action_snippet_and_ref_open(self) -> None:
        app = RocinApp(project="deck-tui")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            # Open Papyrus Deck via Ctrl-O P
            await pilot.press("ctrl+o", "p")
            await pilot.pause()

            # Stepping `status` (draft -> revise) live-updates the embedded Draft Scenes table
            # BEFORE pressing Esc to save to disk!
            await pilot.press("right")
            await pilot.pause()
            deck_modal = app.screen
            assert deck_modal._table_result is not None
            matching_rows = [
                r for r in deck_modal._table_result.rows
                if r.note.path.resolve() == self.scene.path.resolve()
            ]
            self.assertTrue(matching_rows)
            self.assertIn("revise", matching_rows[0].values)
            # Step back to draft before testing batch action below
            await pilot.press("left")
            await pilot.pause()

            # Press [2] (built-in batch action: Mark Revised + Snapshot)
            await pilot.press("2")
            await pilot.pause()
            reloaded = self.ws.load_note(self.scene.path)
            self.assertEqual(reloaded.meta.get("status"), "revise")
            snaps = list_snapshots(self.ws, self.scene.path)
            marked_snaps = [s for s in snaps if "marked-revised" in s.label]
            self.assertTrue(marked_snaps)
            # Snapshot itself captured the updated `status: revise` (not stale `draft`)!
            self.assertIn("status: revise", marked_snaps[0].path.read_text(encoding="utf-8"))

            # Close with Esc after non-closing action -> Papyrus reloads updated metadata cleanly!
            await pilot.press("escape")
            await pilot.pause()
            main_ed = app.query_one("#main-editor", RocinEditor)
            self.assertEqual(main_ed.meta.get("status"), "revise")
            self.assertFalse(main_ed.has_external_change())

            # Reopen Deck and press [1] (Open POV in Ref Split -> opens Kaelen Vance and closes deck)
            await pilot.press("ctrl+o", "p")
            await pilot.pause()
            await pilot.press("1")
            await pilot.pause()
            ref_ed = app.query_one("#reference-editor", RocinEditor)
            self.assertTrue(app.show_reference)
            self.assertEqual(ref_ed.file_path.resolve(), self.char.path.resolve())

            # Reopen Deck and press [3] (Insert Scene Break into Papyrus)
            await pilot.press("ctrl+o", "p")
            await pilot.pause()
            await pilot.press("3")
            await pilot.pause()
            main_ed = app.query_one("#main-editor", RocinEditor)
            self.assertIn("* * *", main_ed.text)

    async def test_create_note_with_research_hub_and_customize_window_builder(self) -> None:
        from rocin.tui.modals import NewNoteModal, PapyrusDeckModal, PapyrusWindowBuilderModal

        app = RocinApp(project="deck-tui")
        async with app.run_test(size=(120, 46)) as pilot:
            await pilot.pause()
            main_ed = app.query_one("#main-editor", RocinEditor)

            # 1. Create a new scene with Papyrus Window = research-hub
            await pilot.press("ctrl+k", "n")
            await pilot.pause()
            nn = app.screen
            self.assertIsInstance(nn, NewNoteModal)
            nn.query_one("#nn-title").value = "Research Scene"
            nn.query_one("#nn-window").value = "research-hub"
            await pilot.press("enter")
            await pilot.pause()

            self.assertIsInstance(main_ed.meta.get("papyrus"), dict)
            self.assertEqual(main_ed.meta["papyrus"]["title"], "Research Hub")

            # Open Research Hub via Ctrl-O P, switch to Table 2 (insert_link), and press C to customize
            await pilot.press("ctrl+o", "p")
            await pilot.pause()
            deck = app.screen
            self.assertIsInstance(deck, PapyrusDeckModal)
            self.assertEqual(deck._deck.title, "Research Hub")

            # Press [C] to open Papyrus Window Builder, validate query, and customize title
            await pilot.press("c")
            await pilot.pause()
            builder = app.screen
            self.assertIsInstance(builder, PapyrusWindowBuilderModal)
            builder.query_one("#pwb-title").value = "First Dawn Research Hub"
            builder.query_one("#pwb-table-query").value = "INVALID QUERY SYNTAX"
            await pilot.press("enter")
            await pilot.pause()
            # Invalid query keeps builder open with inline error
            self.assertIs(app.screen, builder)
            self.assertFalse(builder.query_one("#pwb-error").has_class("hidden"))

            # Fix query and save -> updates frontmatter and reopens Deck with new title
            builder.query_one("#pwb-table-query").value = "TABLE title, kind FROM * SORT title ASC"
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, PapyrusDeckModal)
            self.assertEqual(app.screen._deck.title, "First Dawn Research Hub")
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(main_ed.meta["papyrus"]["title"], "First Dawn Research Hub")

            # 2. Multi-window switching with ']' inside Ctrl-O P
            assert main_ed.file_path is not None
            self.ws.update_note_fields(
                main_ed.file_path,
                {
                    "papyrus": {
                        "windows": [
                            {"title": "Win Alpha", "widgets": ["status"]},
                            {"title": "Win Beta", "widgets": ["pov"]},
                        ]
                    }
                },
            )
            main_ed.load_file(main_ed.file_path, show_frontmatter=False)
            await pilot.press("ctrl+o", "p")
            await pilot.pause()
            self.assertEqual(app.screen._deck.title, "Win Alpha")
            await pilot.press("]")
            await pilot.pause()
            self.assertEqual(app.screen._deck.title, "Win Beta")
            await pilot.press("escape")
            await pilot.pause()

            # 3. Canonical `papyrus.decks:` multi-deck switching + Deck Builder preserves `decks:` key
            # and exposes canonical UI labels (Deck Builder, Deck Title, Customize Deck, Note Type).
            self.ws.update_note_fields(
                main_ed.file_path,
                {
                    "papyrus": {
                        "decks": [
                            {"title": "Deck One", "widgets": ["status"]},
                            {"title": "Deck Two", "widgets": ["pov"]},
                        ]
                    }
                },
            )
            main_ed.load_file(main_ed.file_path, show_frontmatter=False)
            await pilot.press("ctrl+o", "p")
            await pilot.pause()
            deck_modal = app.screen
            self.assertIsInstance(deck_modal, PapyrusDeckModal)
            self.assertEqual(deck_modal._deck.title, "Deck One")
            hints_text = " ".join(str(w.render()) for w in deck_modal.query(".modal-hint"))
            self.assertIn("Customize Deck", hints_text)
            await pilot.press("]")
            await pilot.pause()
            self.assertEqual(deck_modal._deck.title, "Deck Two")

            # Edit Deck Two in Deck Builder -> updates `papyrus.decks[1]` in place
            await pilot.press("c")
            await pilot.pause()
            builder = app.screen
            self.assertIsInstance(builder, PapyrusWindowBuilderModal)
            title_lbl = str(builder.query_one(".modal-title").render())
            self.assertIn("Deck Builder", title_lbl)
            field_lbls = [str(w.render()) for w in builder.query(".field-label")]
            self.assertIn("Deck Title", field_lbls)
            builder.query_one("#pwb-title").value = "Deck Two Revised"
            await pilot.press("enter")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()

            reloaded = self.ws.load_note(main_ed.file_path)
            self.assertIn("decks", reloaded.meta["papyrus"])
            self.assertNotIn("windows", reloaded.meta["papyrus"])
            self.assertEqual(reloaded.meta["papyrus"]["decks"][1]["title"], "Deck Two Revised")

            # 4. NewNoteModal & CreateNoteTypeModal use canonical Note Type / Papyrus Deck labels
            await pilot.press("ctrl+k", "n")
            await pilot.pause()
            nn_labels = " ".join(str(w.render()) for w in app.screen.query(".field-label"))
            self.assertIn("Note Type", nn_labels)
            self.assertIn("Papyrus Deck", nn_labels)
            self.assertNotIn("Papyrus Type", nn_labels)
            self.assertNotIn("Papyrus Window", nn_labels)
            await pilot.press("ctrl+n")
            await pilot.pause()
            npt_title = str(app.screen.query_one(".modal-title").render())
            self.assertEqual(npt_title, "Create Custom Note Type")
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("escape")


if __name__ == "__main__":
    unittest.main(verbosity=2)
