"""Regression tests for Phase 3 solidification (TUI refresh, async modals, themes, chords & CLI)."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rocin.cli.common import get_editor_cmd
from rocin.cli.parser import _reorder_new_subcommand_args, normalize_argv
from rocin.core import (
    Binder,
    create_project,
    init_external_project,
    load_config,
    save_config,
)
from rocin.tui import launcher
from rocin.tui.app import RocinApp
from rocin.tui.chords import CHORD_ACTION_MAP
from rocin.tui.modals.outliner import OutlinerModal
from rocin.tui.modals.projects import ProjectModal


class Phase3SolidificationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._orig_rocin_dir = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

    def tearDown(self) -> None:
        if self._orig_rocin_dir is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self._orig_rocin_dir
        self._tmp.cleanup()

    async def test_project_modal_typed_entries_handle_active_in_folder_name(self) -> None:
        ws = create_project("alpha", root_dir=self.root)
        ext_dir = self.root / "novel (active)"
        init_external_project(ext_dir, root_dir=self.root)

        app = RocinApp(project="alpha")
        async with app.run_test() as pilot:
            await pilot.pause()
            modal = ProjectModal(active_project="alpha", root_dir=self.root)
            app.push_screen(modal)
            await pilot.pause()

            active_entries = [e for e in modal._entries if e.is_active]
            self.assertEqual(len(active_entries), 1)
            self.assertEqual(active_entries[0].kind, "project")
            self.assertEqual(active_entries[0].project_name, "alpha")

            ext_entries = [e for e in modal._entries if e.kind == "external"]
            self.assertEqual(len(ext_entries), 1)
            self.assertFalse(ext_entries[0].is_active)
            self.assertEqual(ext_entries[0].ext_path, ext_dir.resolve())
            ws.init()

    async def test_custom_theme_hot_reloads_css_and_editor_on_edit(self) -> None:
        ws = create_project("theme-reload", root_dir=self.root)
        themes_dir = ws.base_dir / "themes"
        themes_dir.mkdir(exist_ok=True)
        theme_file = themes_dir / "candlelight.yaml"
        theme_file.write_text(
            "label: Candlelight\nbase: sepia-night\ncolors:\n  bg: '#111111'\n",
            encoding="utf-8",
        )

        app = RocinApp(project="theme-reload", theme_override="candlelight")
        async with app.run_test() as pilot:
            await pilot.pause()
            key = ("rocin-custom-theme", "candlelight")
            self.assertIn(key, app.stylesheet.source)
            self.assertIn("#111111", app.stylesheet.source[key].content)

            # Edit the theme YAML on disk and reload while the same theme remains active
            theme_file.write_text(
                "label: Candlelight\nbase: sepia-night\ncolors:\n  bg: '#222222'\n",
                encoding="utf-8",
            )
            app._refresh_theme_registry()
            app._apply_theme()
            await pilot.pause()

            self.assertIn("#222222", app.stylesheet.source[key].content)
            self.assertNotIn("#111111", app.stylesheet.source[key].content)
            self.assertEqual(app._registered_custom_themes["candlelight"].bg, "#222222")

    async def test_zen_mode_does_not_persist_zero_help_and_restores_preview(self) -> None:
        ws = create_project("zen-safe", root_dir=self.root)
        ws.create_note("Chapter One", template="scene")
        cfg = load_config(self.root)
        cfg["help_level"] = 2
        cfg["show_papyrus_hud"] = True
        cfg["show_binder"] = True
        save_config(cfg, root_dir=self.root)

        app = RocinApp(project="zen-safe")
        async with app.run_test() as pilot:
            await pilot.pause()
            self.assertEqual(app.help_level, 2)
            app.cmd_toggle_preview()
            self.assertTrue(app.show_preview)

            app.cmd_toggle_zen()
            self.assertTrue(app.zen_mode)
            self.assertEqual(app.help_level, 0)
            self.assertFalse(app.show_preview)

            # Saving preferences while in Zen Mode must NOT persist help_level=0
            app._save_preferences()
            saved = load_config(self.root)
            self.assertEqual(saved["help_level"], 2)
            self.assertTrue(saved["show_papyrus_hud"])
            self.assertTrue(saved["show_binder"])

            # Toggling Zen OFF restores show_preview and help_level
            app.cmd_toggle_zen()
            self.assertFalse(app.zen_mode)
            self.assertTrue(app.show_preview)
            self.assertEqual(app.help_level, 2)

            # Leaving Zen via toggling Binder also restores help_level=2 instead of persisting 0
            app.cmd_toggle_zen()
            self.assertEqual(app.help_level, 0)
            app.cmd_toggle_binder()
            self.assertFalse(app.zen_mode)
            self.assertEqual(app.help_level, 2)
            self.assertEqual(load_config(self.root)["help_level"], 2)

    async def test_focus_reference_clears_preview_pane(self) -> None:
        ws = create_project("ref-preview", root_dir=self.root)
        ws.create_note("Scene A", template="scene")

        app = RocinApp(project="ref-preview")
        async with app.run_test() as pilot:
            await pilot.pause()
            app.cmd_toggle_preview()
            self.assertTrue(app.show_preview)

            app.cmd_focus_reference()
            await pilot.pause()

            self.assertFalse(app.show_preview)
            self.assertTrue(app.show_reference)
            self.assertFalse(app.query_one("#reference-pane").has_class("hidden"))
            self.assertTrue(app.query_one("#preview-pane").has_class("hidden"))

    async def test_save_preferences_preserves_concurrent_cli_config_keys(self) -> None:
        ws = create_project("cfg-merge", root_dir=self.root)
        ws.create_note("Intro", template="scene")

        app = RocinApp(project="cfg-merge")
        async with app.run_test() as pilot:
            await pilot.pause()
            # Simulate another process (e.g. scribe CLI) updating unrelated keys in config.yaml
            external_cfg = load_config(self.root)
            external_cfg["trash_retention_days"] = 45
            external_cfg["session_word_goal"] = 2000
            save_config(external_cfg, root_dir=self.root)

            app.cmd_cycle_theme()
            reloaded = load_config(self.root)
            self.assertEqual(reloaded["trash_retention_days"], 45)
            self.assertEqual(reloaded["session_word_goal"], 2000)
            self.assertEqual(reloaded["theme"], app.active_theme)

    def test_outliner_collect_rows_loads_each_scene_once(self) -> None:
        ws = create_project("outliner-perf", root_dir=self.root)
        n1 = ws.create_note("Scene One", template="scene", extra_meta={"word_goal": 500})
        n2 = ws.create_note("Scene Two", template="scene", extra_meta={"word_goal": 700})
        binder = Binder(ws)
        part = binder.add_folder("Part I")
        chap = binder.add_folder("Chapter 1", parent_id=part.id)
        for node in list(binder.draft):
            if node.node_type == "file":
                binder.move_into_folder(node.id, chap.id)

        modal = OutlinerModal(ws, binder)
        load_calls = 0
        orig_load = ws.load_note

        def counting_load(path: Path):
            nonlocal load_calls
            load_calls += 1
            return orig_load(path)

        with mock.patch.object(ws, "load_note", side_effect=counting_load):
            rows, total_scenes, total_words, total_goal = modal._collect_rows()

        self.assertEqual(load_calls, 2)
        self.assertEqual(total_scenes, 2)
        self.assertEqual(total_goal, 1200)
        self.assertGreater(total_words, 0)
        folder_rows = [r for r in rows if r.node_type == "folder"]
        self.assertEqual(len(folder_rows), 2)
        self.assertEqual(folder_rows[0].scene_count, 2)
        self.assertEqual(folder_rows[0].goal, 1200)
        self.assertEqual(folder_rows[1].scene_count, 2)
        self.assertEqual(folder_rows[1].goal, 1200)
        self.assertTrue(n1.path.exists() and n2.path.exists())

    def test_cli_normalize_argv_respects_double_dash_and_attached_p_flag(self) -> None:
        out = normalize_argv(["quick", "—help", "--", "—help", "—version"])
        self.assertEqual(out, ["quick", "--help", "--", "—help", "—version"])

        reordered = _reorder_new_subcommand_args(
            ["-pmybook", "new", "Chapter 1", ":draft", "-t", "scene", "--no-edit"]
        )
        self.assertEqual(
            reordered,
            ["-pmybook", "new", "-t", "scene", "--no-edit", "Chapter 1", ":draft"],
        )

    def test_rocin_launcher_rejects_unknown_project_and_mutually_exclusive_flags(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as cm:
                launcher.main(["--project", "does-not-exist"])
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("Unknown project", stderr.getvalue())

        stderr2 = io.StringIO()
        with contextlib.redirect_stderr(stderr2):
            with self.assertRaises(SystemExit) as cm2:
                launcher.main(["--demo", "--init"])
        self.assertEqual(cm2.exception.code, 2)

    def test_chord_action_map_completeness_and_single_dispatch(self) -> None:
        for chord, action_name in CHORD_ACTION_MAP.items():
            method_name = f"cmd_{action_name}"
            self.assertTrue(
                callable(getattr(RocinApp, method_name, None)),
                f"Chord {chord} maps to missing handler RocinApp.{method_name}",
            )

    def test_get_editor_cmd_prefers_visual_and_warns_on_missing(self) -> None:
        with mock.patch.dict(os.environ, {"VISUAL": "nano", "EDITOR": "vim"}, clear=False):
            with mock.patch("shutil.which", side_effect=lambda cmd: f"/usr/bin/{cmd}"):
                self.assertEqual(get_editor_cmd(), ["nano"])

        stderr = io.StringIO()
        with mock.patch.dict(
            os.environ,
            {"VISUAL": "", "EDITOR": "definitely-not-a-real-editor-xyz"},
            clear=False,
        ):
            with mock.patch(
                "shutil.which",
                side_effect=lambda cmd: "/usr/bin/vim" if cmd == "vim" else None,
            ):
                with contextlib.redirect_stderr(stderr):
                    cmd = get_editor_cmd()
        self.assertEqual(cmd, ["vim"])
        self.assertIn("not found in PATH", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
