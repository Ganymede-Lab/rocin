"""Tests for YAML UI schemas, widgets, validation, `scribe schemas`, and PropertiesModal."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from rocin.cli import main as scribe_main
from rocin.core import (
    FieldSpec,
    create_project,
    create_schema_file,
    cycle_widget_value,
    discover_schemas,
    format_widget_value,
    resolve_schema_for_note,
    validate_workspace_schemas,
)
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor


class TestSchemasAndValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.ws = create_project("schema-book", root_dir=self.root)
        self.char = self.ws.create_note("Kaelen Vance", template="character")
        self.scene = self.ws.create_note(
            "Opening Frost",
            template="scene",
            extra_meta={"status": "draft", "pov": "Kaelen Vance", "tension": 3, "canon": True},
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_builtin_and_project_override_schemas(self) -> None:
        schemas = discover_schemas(self.ws)
        self.assertIn("scene", schemas)
        self.assertEqual(schemas["scene"].origin, "built-in")

        # Create a custom project override schema for `location`
        loc_schema_path = create_schema_file(self.ws, "location")
        self.assertTrue(loc_schema_path.exists())
        schemas2 = discover_schemas(self.ws)
        self.assertIn("location", schemas2)
        self.assertEqual(schemas2["location"].origin, "project")

        resolved = resolve_schema_for_note(self.ws, self.ws.load_note(self.scene.path))
        self.assertEqual(resolved.kind, "scene")

    def test_widget_formatting_and_cycling(self) -> None:
        sel = FieldSpec(name="status", widget="select", options=["draft", "revise", "final"])
        self.assertEqual(cycle_widget_value(sel, "draft", 1, self.ws), "revise")
        self.assertEqual(cycle_widget_value(sel, "final", 1, self.ws), "draft")

        lnk = FieldSpec(name="pov", widget="link", source="character")
        self.assertEqual(cycle_widget_value(lnk, None, 1, self.ws), "Kaelen Vance")

        prog = FieldSpec(name="word_goal", widget="progress", step=250, default=1000)
        self.assertEqual(cycle_widget_value(prog, 1000, 1, self.ws), 1250)
        self.assertIn("50%", format_widget_value(prog, 1000, word_count=500))

        rat = FieldSpec(name="tension", widget="rating", max_value=5)
        self.assertEqual(cycle_widget_value(rat, 4, 1, self.ws), 5)
        self.assertEqual(cycle_widget_value(rat, 5, 1, self.ws), 5)
        self.assertEqual(format_widget_value(rat, 3), "★★★☆☆ (3/5)")

        tog = FieldSpec(name="canon", widget="toggle")
        self.assertTrue(cycle_widget_value(tog, False, 1, self.ws))
        self.assertEqual(format_widget_value(tog, True), "[x] yes")

    def test_schema_validation_and_cli_commands(self) -> None:
        # Initially valid
        self.assertEqual(validate_workspace_schemas(self.ws), [])

        # Introduce bad select option, broken character link, and invalid rating
        self.ws.update_note_fields(
            self.scene.path,
            {"status": "bogus", "pov": "Nonexistent Hero", "tension": 9},
        )
        issues = validate_workspace_schemas(self.ws)
        fields_flagged = {i.field for i in issues}
        self.assertEqual(fields_flagged, {"status", "pov", "tension"})

        # CLI `scribe schemas validate` exits 1 and prints issues
        old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)
        out, err = io.StringIO(), io.StringIO()
        code = 0
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    scribe_main(["-p", "schema-book", "schemas", "validate"])
                except SystemExit as exc:
                    code = exc.code if isinstance(exc.code, int) else 1
        finally:
            if old_rocin is None:
                os.environ.pop("ROCIN_DIR", None)
            else:
                os.environ["ROCIN_DIR"] = old_rocin

        self.assertEqual(code, 1)
        self.assertIn("Broken character link", out.getvalue())

    def test_value_mode_progress_meter_and_papyrus_hud_formatter(self) -> None:
        from rocin.core import (
            FieldSpec,
            NoteSchema,
            cycle_widget_value,
            format_papyrus_hud_fields,
            format_widget_value,
        )

        pct_spec = FieldSpec(
            name="draft_completion",
            widget="progress",
            label="Draft Completion",
            mode="value",
            max_value=100,
            step=25,
            unit="%",
        )
        self.assertEqual(format_widget_value(pct_spec, 50), "[█████░░░░░]  50%")
        self.assertEqual(cycle_widget_value(pct_spec, 75, 1, self.ws), 100)
        self.assertEqual(cycle_widget_value(pct_spec, 100, 1, self.ws), 100)  # clamped at max
        self.assertEqual(cycle_widget_value(pct_spec, 0, -1, self.ws), 0)  # clamped at 0

        passes_spec = FieldSpec(
            name="revision_passes",
            widget="progress",
            label="Revisions",
            mode="value",
            max_value=3,
            step=1,
            unit="passes",
        )
        self.assertEqual(format_widget_value(passes_spec, 2), "[███████░░░]  66% (2/3 passes)")

        schema = NoteSchema(
            kind="scene",
            title="Scene Properties",
            fields=[
                FieldSpec(name="status", widget="select", label="Status", options=["draft", "revise"]),
                FieldSpec(name="word_goal", widget="progress", label="Word Goal", mode="words", step=250),
                pct_spec,
            ],
        )
        hud = format_papyrus_hud_fields(
            schema,
            {"status": "revise", "word_goal": 100, "draft_completion": 50},
            word_count=60,
        )
        self.assertIn("Status: revise", hud)
        self.assertIn("Word Goal [██████░░░░]  60% (60/100w)", hud)
        self.assertIn("Draft Completion [█████░░░░░]  50%", hud)

        # Explicit papyrus.pinned filters and orders the strip
        pinned_hud = format_papyrus_hud_fields(
            schema,
            {
                "status": "revise",
                "word_goal": 100,
                "draft_completion": 50,
                "papyrus": {"pinned": ["word_goal"]},
            },
            word_count=60,
        )
        self.assertIn("Word Goal", pinned_hud)
        self.assertNotIn("Status:", pinned_hud)


class TestPropertiesModalTUI(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

        self.ws = create_project("prop-tui", root_dir=self.root)
        self.char = self.ws.create_note("Kaelen Vance", template="character")
        self.scene = self.ws.create_note("Dawning Era", template="scene")

    def tearDown(self) -> None:
        if self.old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self.old_rocin
        self.tmp.cleanup()

    async def test_properties_modal_cycles_widgets_adds_custom_field_and_saves(self) -> None:
        app = RocinApp(project="prop-tui")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            # Open YAML Properties Modal via Ctrl-K Y
            await pilot.press("ctrl+k", "y")
            await pilot.pause()

            # Field 0: status (draft -> revise via Right)
            await pilot.press("right")
            # Field 1: pov (link -> Kaelen Vance via Down + Right)
            await pilot.press("down", "right")
            # Field 2: word_goal (progress -> 1500 + 250 = 1750 via Down + Right)
            await pilot.press("down", "right")
            # Field 3: tension (rating -> 1 via Down + Right)
            await pilot.press("down", "right")
            # Field 4: canon (toggle -> True via Down + Space)
            await pilot.press("down", "space")

            # Add a custom arbitrary YAML field via 'a'
            await pilot.press("a")
            await pilot.pause()
            prompt = app.screen
            prompt.query_one("#prompt-input").value = "weather=blizzard"
            await pilot.press("enter")
            await pilot.pause()

            # Newly added field must be highlighted at the bottom of the list (not snapped to row 0)
            lv = app.screen.query_one("#prop-list")
            self.assertEqual(lv.index, len(lv.children) - 1)
            self.assertTrue(lv.children[lv.index].highlighted)

            # Save & close with Escape
            await pilot.press("escape")
            await pilot.pause()

            reloaded = self.ws.load_note(self.scene.path)
            self.assertEqual(reloaded.meta.get("status"), "revise")
            self.assertEqual(reloaded.meta.get("pov"), "Kaelen Vance")
            self.assertEqual(reloaded.meta.get("word_goal"), 1750)
            self.assertEqual(reloaded.meta.get("tension"), 1)
            self.assertIs(reloaded.meta.get("canon"), True)
            self.assertEqual(reloaded.meta.get("weather"), "blizzard")

            # Papyrus editor reflects updated metadata
            main_ed = app.query_one("#main-editor", RocinEditor)
            self.assertEqual(main_ed.meta.get("status"), "revise")


if __name__ == "__main__":
    unittest.main(verbosity=2)
