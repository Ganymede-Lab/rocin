"""End-to-end tests for Track B (v0.8.0): Preview, Project Replace, Outliner, Stats & YAML Extensibility."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from textual.widgets import Input, Markdown, Static

from rocin.cli import main as scribe_main
from rocin.core import (
    Binder,
    apply_project_replace,
    build_papyrus_preset,
    compute_workspace_stats,
    create_demo_project,
    create_project,
    discover_custom_themes,
    discover_papyrus_presets,
    discover_query_presets,
    format_stats_json,
    format_stats_text,
    list_snapshots,
    preview_project_replace,
    render_preview_markdown,
)
from rocin.core.papyrus import list_papyrus_presets
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import LedgerModal, OutlinerModal, ProjectReplaceModal
from rocin.tui.themes import discover_theme_palettes


class TestTrackBCoreAndCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

    def tearDown(self) -> None:
        if self.old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self.old_rocin
        self.tmp.cleanup()

    def test_declarative_yaml_extensibility_themes_queries_presets_and_css_safety(self) -> None:
        ws = create_project("ext-novel", root_dir=self.root)

        # 1) Custom user theme (themes/midnight-ink.yaml) + CSS injection rejected
        themes_dir = ws.base_dir / "themes"
        themes_dir.mkdir(parents=True, exist_ok=True)
        (themes_dir / "midnight-ink.yaml").write_text(
            """label: Midnight Ink
base: sepia-night
colors:
  bg: "#12161f"
  fg: "#dce3f0"
  accent: "#7aa2f7"
  border: "#111; } Screen { background: red"
""",
            encoding="utf-8",
        )
        custom = discover_custom_themes(ws)
        self.assertIn("midnight-ink", custom)
        self.assertEqual(custom["midnight-ink"]["colors"]["bg"], "#12161f")
        self.assertNotIn("border", custom["midnight-ink"]["colors"])

        order, palettes, labels = discover_theme_palettes(ws)
        self.assertIn("midnight-ink", order)
        self.assertEqual(palettes["midnight-ink"].bg, "#12161f")
        self.assertIn("Midnight Ink", labels["midnight-ink"])

        # 2) Project saved Ledger queries (queries.yaml)
        (ws.base_dir / "queries.yaml").write_text(
            """queries:
  - label: Unfinished Drafts
    query: 'TABLE title, status FROM draft WHERE status != "final"'
""",
            encoding="utf-8",
        )
        merged = discover_query_presets(ws, [("All Drafts", "TABLE title FROM draft")])
        labels_only = [lbl for lbl, _ in merged]
        self.assertIn("All Drafts", labels_only)
        self.assertIn("Unfinished Drafts", labels_only)

        # 3) Custom Papyrus Deck presets (schemas/presets.yaml)
        schemas_dir = ws.base_dir / "schemas"
        schemas_dir.mkdir(parents=True, exist_ok=True)
        (schemas_dir / "presets.yaml").write_text(
            """presets:
  lore-bench:
    title: Lore Bench
    widgets: [status, pov]
    tables:
      - label: All Notes
        query: TABLE title, kind FROM *
        on_select: open_reference
""",
            encoding="utf-8",
        )
        self.assertIn("lore-bench", discover_papyrus_presets(ws))
        self.assertIn("lore-bench", list_papyrus_presets(ws))
        built = build_papyrus_preset("lore-bench", kind="scene", workspace=ws)
        self.assertIsNotNone(built)
        self.assertEqual(built["title"], "Lore Bench")

    def test_stats_engine_and_scribe_stats_cli(self) -> None:
        ws, _ = create_demo_project(root_dir=self.root)
        stats = compute_workspace_stats(ws)
        self.assertEqual(stats.project, "la-mancha")
        self.assertGreater(stats.total_draft_words, 200)
        self.assertGreaterEqual(stats.draft_scenes, 3)
        self.assertTrue(any("Part I" in ch for ch, _, _, _ in stats.by_chapter))
        self.assertTrue(any(pov == "Don Quixote" for pov, _, _ in stats.by_pov))

        text = format_stats_text(stats)
        self.assertIn("By Chapter:", text)
        self.assertIn("By POV:", text)
        self.assertIn("Don Quixote", text)

        parsed_json = json.loads(format_stats_json(stats))
        self.assertEqual(parsed_json["project"], "la-mancha")
        self.assertEqual(parsed_json["total_draft_words"], stats.total_draft_words)

        out = io.StringIO()
        with redirect_stdout(out):
            scribe_main(["-p", "la-mancha", "stats", "--json"])
        cli_data = json.loads(out.getvalue())
        self.assertEqual(cli_data["draft_scenes"], stats.draft_scenes)

    def test_project_wide_find_and_replace_scope_frontmatter_and_snapshots(self) -> None:
        ws = create_project("rep-book", root_dir=self.root)
        s1 = ws.create_note(
            "Opening",
            template="scene",
            extra_meta={"pov": "Alonso", "status": "draft"},
        )
        ws.save_note_text(
            s1.path,
            s1.content + "\nAlonso rode toward the ridge. Alonso saw the windmills.\n",
        )
        c1 = ws.create_note("Alonso", template="character")
        ws.save_note_text(c1.path, c1.content + "\nAlonso prefers old armor.\n")

        # Body-only draft preview finds 2 occurrences in s1, skipping YAML pov: Alonso
        draft_hits = preview_project_replace(ws, "Alonso", scope="draft", include_frontmatter=False)
        self.assertEqual(len(draft_hits), 1)
        self.assertEqual(draft_hits[0].match_count, 2)

        # Apply literal replacement with backslash safety & snapshot backup
        summary = apply_project_replace(
            ws,
            "Alonso",
            "Don Quixote",
            scope="draft",
            include_frontmatter=False,
            create_snapshots=True,
        )
        self.assertEqual(summary.files_changed, 1)
        self.assertEqual(summary.replacements, 2)
        self.assertEqual(summary.snapshots_created, 1)

        reloaded = ws.load_note(s1.path)
        self.assertEqual(reloaded.meta.get("pov"), "Alonso")  # Frontmatter untouched!
        self.assertIn("Don Quixote rode toward the ridge", reloaded.body)
        self.assertNotIn("Alonso rode", reloaded.body)

        snaps = list_snapshots(ws, s1.path)
        self.assertTrue(any(s.label == "pre-replace" for s in snaps))

        # Now replace with include_frontmatter=True across all notes
        summary_all = apply_project_replace(
            ws,
            "Alonso",
            "Quijano",
            scope="all",
            include_frontmatter=True,
            create_snapshots=True,
        )
        self.assertEqual(summary_all.files_changed, 2)
        self.assertEqual(ws.load_note(s1.path).meta.get("pov"), "Quijano")

    def test_live_markdown_and_inline_ledger_preview_rendering(self) -> None:
        ws, _ = create_demo_project(root_dir=self.root)
        ledger_note = ws.load_note(ws.draft_dir / "03-manuscript-ledger.md")
        md = render_preview_markdown(ws, ledger_note.content, context_note=ledger_note)
        # Frontmatter stripped, inline ```ledger evaluated into GFM Markdown tables!
        self.assertNotIn("type: scene", md)
        self.assertIn("| Title |", md)
        self.assertIn("Rocinante", md)
        self.assertIn("The Knight of La Mancha", md)

        # Broken Ledger query renders friendly inline error without crashing
        bad = "# Test\n\n```ledger\nNOT A VALID QUERY\n```\n"
        bad_md = render_preview_markdown(ws, bad)
        self.assertIn("Ledger syntax error", bad_md)


class TestTrackBTUI(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

    def tearDown(self) -> None:
        if self.old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self.old_rocin
        self.tmp.cleanup()

    async def test_tui_preview_outliner_replace_session_delta_and_custom_theme(self) -> None:
        ws, _ = create_demo_project(root_dir=self.root)
        # Add custom theme & custom query preset inside la-mancha
        themes_dir = ws.base_dir / "themes"
        themes_dir.mkdir(parents=True, exist_ok=True)
        (themes_dir / "candlelight.yaml").write_text(
            "label: Candlelight\nbase: sepia-night\ncolors:\n  bg: '#211c14'\n  fg: '#ebdcb9'\n",
            encoding="utf-8",
        )
        (ws.base_dir / "queries.yaml").write_text(
            "queries:\n  - label: All Steeds\n    query: 'TABLE title, rider FROM steeds'\n",
            encoding="utf-8",
        )

        app = RocinApp(project="la-mancha", theme_override="candlelight")
        async with app.run_test(size=(130, 42)) as pilot:
            await pilot.pause()

            # 1) Custom YAML theme applied cleanly
            self.assertEqual(app.active_theme, "candlelight")
            self.assertIn("theme-candlelight", app.screen.classes)

            # 2) Session word delta appears in status bar when typing in a Draft scene
            editor = app.query_one("#main-editor", RocinEditor)
            editor.insert("\nOne two three four five six.\n")
            await pilot.pause()
            status_text = str(app.query_one("#status-bar", Static).render())
            self.assertIn("[+6w]", status_text)

            # 3) Live Markdown & Inline Ledger Preview (Ctrl-O M) swaps with Reference Split
            ledger_path = ws.draft_dir / "03-manuscript-ledger.md"
            app._open_in_main(ledger_path)
            await pilot.pause()
            app.cmd_toggle_preview()
            await pilot.pause()
            self.assertTrue(app.show_preview)
            self.assertFalse(app.query_one("#preview-pane").has_class("hidden"))
            self.assertTrue(app.query_one("#reference-pane").has_class("hidden"))
            self.assertIsNotNone(app.query_one("#preview-markdown", Markdown))
            app.cmd_toggle_preview()
            await pilot.pause()
            self.assertFalse(app.show_preview)

            # 4) Outliner / Corkboard (Ctrl-Q O) opens & reorders cleanly
            app.cmd_outliner_dialog()
            await pilot.pause()
            self.assertIsInstance(app.screen, OutlinerModal)
            first_before = app.binder.draft[0].id
            await pilot.press("j")  # Move first top-level Draft item down
            await pilot.pause()
            self.assertEqual(app.binder.draft[1].id, first_before)
            await pilot.press("escape")
            await pilot.pause()

            # 5) LedgerModal loads custom queries.yaml preset
            app.cmd_dataview_dialog()
            await pilot.pause()
            self.assertIsInstance(app.screen, LedgerModal)
            presets_text = str(app.screen.query_one("#dv-presets", Static).render())
            self.assertIn("All Steeds", presets_text)
            await pilot.press("escape")
            await pilot.pause()

            # 6) Project-Wide Find & Replace modal (Ctrl-Q A) previews matches
            app.cmd_project_replace()
            await pilot.pause()
            self.assertIsInstance(app.screen, ProjectReplaceModal)
            find_inp = app.screen.query_one("#rep-find", Input)
            find_inp.value = "Rocinante"
            await pilot.pause()
            rep_summary = str(app.screen.query_one("#rep-summary", Static).render())
            self.assertIn("match(es)", rep_summary)
            await pilot.press("escape")
            await pilot.pause()


if __name__ == "__main__":
    unittest.main(verbosity=2)
