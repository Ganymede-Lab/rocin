"""Tests for arbitrary folder / Git repo workspaces, CWD auto-detection, .gitignore, and storage settings."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from rocin.cli import main as cli_main
from rocin.core import (
    Binder,
    Workspace,
    compile_manuscript,
    detect_cwd_project,
    ensure_rocin_gitignore,
    get_root_dir,
    init_external_project,
    is_rocin_project_dir,
    link_external_project,
    list_linked_projects,
    load_local_settings,
    run_ledger_query,
    set_storage_root,
    unlink_external_project,
)
from rocin.core import workspace as ws_mod
from rocin.tui.app import RocinApp
from rocin.tui.modals import ConfirmModal, ProjectModal, PromptModal, StorageModal, WelcomeModal


def run_cli(argv: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    old_cwd = Path.cwd()
    code = 0
    try:
        if cwd is not None:
            os.chdir(cwd)
        with redirect_stdout(out), redirect_stderr(err):
            try:
                cli_main(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
    finally:
        os.chdir(old_cwd)
    return code, out.getvalue(), err.getvalue()


class TestExternalWorkspaces(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name).resolve()
        self.rocin_root = self.tmp_root / "rocin-root"
        self.settings_file = self.tmp_root / "settings.yaml"
        self.repo_dir = self.tmp_root / "my-novel-repo"
        self.repo_dir.mkdir(parents=True)
        (self.repo_dir / ".git").mkdir()

        self._old_rocin = os.environ.get("ROCIN_DIR")
        self._old_settings = os.environ.get("ROCIN_SETTINGS_FILE")
        os.environ["ROCIN_DIR"] = str(self.rocin_root)
        os.environ["ROCIN_SETTINGS_FILE"] = str(self.settings_file)

    def tearDown(self) -> None:
        if self._old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self._old_rocin
        if self._old_settings is None:
            os.environ.pop("ROCIN_SETTINGS_FILE", None)
        else:
            os.environ["ROCIN_SETTINGS_FILE"] = self._old_settings
        self._tmp.cleanup()

    def test_external_workspace_init_crud_gitignore_and_security(self) -> None:
        self.assertFalse(is_rocin_project_dir(self.repo_dir))
        ws, added = init_external_project(
            self.repo_dir,
            root_dir=self.rocin_root,
            add_gitignore=True,
        )
        self.assertTrue(ws.is_external)
        self.assertTrue(ws.is_project)
        self.assertTrue(ws.is_git_repo)
        self.assertEqual(ws.base_dir, self.repo_dir)
        self.assertTrue(is_rocin_project_dir(self.repo_dir))
        self.assertEqual(added, ["exports/", ".trash/"])

        # .gitignore is idempotent and preserves existing user rules
        gi = self.repo_dir / ".gitignore"
        gi.write_text(".DS_Store\n" + gi.read_text(encoding="utf-8"), encoding="utf-8")
        added_again = ensure_rocin_gitignore(self.repo_dir)
        self.assertEqual(added_again, [])
        self.assertIn(".DS_Store", gi.read_text(encoding="utf-8"))

        # Full CRUD, Binder, Ledger, Trash, Compile stay confined inside repo_dir
        note = ws.create_note("Chapter One", template="scene", extra_meta={"pov": "Alonso"})
        self.assertEqual(note.path.parent, self.repo_dir / "draft")
        binder = Binder(ws)
        binder.add_file(note.path, title="Chapter One")
        binder.save()
        res = run_ledger_query(ws, "TABLE title, pov FROM draft")
        self.assertEqual(len(res.rows), 1)
        self.assertEqual(res.rows[0].values, ["Chapter One", "Alonso"])

        compiled = compile_manuscript(ws, fmt="markdown", title="My Novel")
        self.assertTrue(compiled.exists())
        self.assertEqual(compiled.parent, self.repo_dir / "exports")

        # Linked bookmark works and unlink leaves files untouched
        self.assertIn(self.repo_dir, list_linked_projects(self.rocin_root))
        self.assertTrue(unlink_external_project(self.repo_dir, root_dir=self.rocin_root))
        self.assertNotIn(self.repo_dir, list_linked_projects(self.rocin_root))
        self.assertTrue(note.path.exists())

        # Symlinked directory refused
        sym_dir = self.tmp_root / "sym-repo"
        sym_dir.symlink_to(self.repo_dir)
        with self.assertRaises(ValueError):
            Workspace(root_dir=self.rocin_root, base_dir=sym_dir)

    def test_detect_cwd_project_walks_up_and_stops_at_non_rocin_git_root(self) -> None:
        init_external_project(self.repo_dir, root_dir=self.rocin_root)
        draft_sub = self.repo_dir / "draft" / "part1"
        draft_sub.mkdir(parents=True)

        self.assertEqual(detect_cwd_project(self.repo_dir, root_dir=self.rocin_root), self.repo_dir)
        self.assertEqual(detect_cwd_project(draft_sub, root_dir=self.rocin_root), self.repo_dir)

        other_git = self.tmp_root / "code-repo"
        (other_git / ".git").mkdir(parents=True)
        (other_git / "src").mkdir()
        self.assertIsNone(detect_cwd_project(other_git / "src", root_dir=self.rocin_root))

    def test_storage_mode_settings_and_env_override(self) -> None:
        fake_icloud_docs = self.tmp_root / "CloudDocs"
        fake_icloud_docs.mkdir()
        fake_icloud_root = fake_icloud_docs / "Scribe"
        fake_local_root = self.tmp_root / "LocalRocin"
        fake_custom_root = self.tmp_root / "CustomWriting"

        with (
            mock.patch.dict(os.environ, {}, clear=False),
            mock.patch.object(ws_mod, "ICLOUD_DOCS_DIR", fake_icloud_docs),
            mock.patch.object(ws_mod, "DEFAULT_ROOT_DIR", fake_icloud_root),
            mock.patch.object(ws_mod, "LOCAL_FALLBACK_ROOT_DIR", fake_local_root),
        ):
            os.environ.pop("ROCIN_DIR", None)
            os.environ.pop("SCRIBE_DIR", None)

            self.assertEqual(get_root_dir(), fake_icloud_root)

            self.assertEqual(set_storage_root("local"), fake_local_root)
            self.assertEqual(load_local_settings()["storage_mode"], "local")
            self.assertEqual(get_root_dir(), fake_local_root)

            self.assertEqual(set_storage_root("custom", fake_custom_root), fake_custom_root)
            self.assertEqual(get_root_dir(), fake_custom_root)

            self.assertEqual(set_storage_root("icloud"), fake_icloud_root)
            self.assertEqual(get_root_dir(), fake_icloud_root)

            # ROCIN_DIR always overrides settings.yaml
            os.environ["ROCIN_DIR"] = str(self.rocin_root)
            self.assertEqual(get_root_dir(), self.rocin_root)

    def test_scribe_cli_init_dir_flag_cwd_detection_and_link_commands(self) -> None:
        code, out, err = run_cli(["init", str(self.repo_dir), "--gitignore"])
        self.assertEqual(code, 0, err)
        self.assertIn("Initialized Rocin project", out)
        self.assertIn("exports/", out)

        # -C flag targets external repo directly
        code_n, _, err_n = run_cli(
            ["-C", str(self.repo_dir), "new", "Opening Sail", "-t", "scene", "--no-edit"]
        )
        self.assertEqual(code_n, 0, err_n)

        # Standing inside repo_dir/draft auto-detects the repo without flags
        code_l, out_l, err_l = run_cli(["list"], cwd=self.repo_dir / "draft")
        self.assertEqual(code_l, 0, err_l)
        self.assertIn("Opening Sail", out_l)

        # projects list displays linked external git repo
        code_p, out_p, err_p = run_cli(["projects", "list"])
        self.assertEqual(code_p, 0, err_p)
        self.assertIn("my-novel-repo", out_p)
        self.assertIn("git", out_p)

        # unlink and re-link via CLI
        code_u, _, err_u = run_cli(["projects", "unlink", str(self.repo_dir)])
        self.assertEqual(code_u, 0, err_u)
        code_k, _, err_k = run_cli(["projects", "link", str(self.repo_dir)])
        self.assertEqual(code_k, 0, err_k)

        # storage status prints cleanly
        code_s, out_s, err_s = run_cli(["projects", "storage"])
        self.assertEqual(code_s, 0, err_s)
        self.assertIn("Storage root:", out_s)

    async def test_tui_welcome_opens_git_repo_with_init_and_gitignore_prompts(self) -> None:
        app = RocinApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            self.assertIsInstance(app.screen, WelcomeModal)

            # Press 3 -> Open existing folder or Git repo
            await pilot.press("3")
            await pilot.pause()
            self.assertIsInstance(app.screen, PromptModal)
            app.screen.query_one("#prompt-input").value = str(self.repo_dir)
            await pilot.press("enter")
            await pilot.pause()

            # Confirms initialization because binder.yaml does not exist yet
            self.assertIsInstance(app.screen, ConfirmModal)
            await pilot.press("y")
            await pilot.pause()

            # Confirms .gitignore update because .git/ exists
            self.assertIsInstance(app.screen, ConfirmModal)
            await pilot.press("y")
            await pilot.pause()

            self.assertTrue(app.workspace.is_external)
            self.assertEqual(app.workspace.base_dir, self.repo_dir)
            self.assertTrue((self.repo_dir / "binder.yaml").exists())
            gi_text = (self.repo_dir / ".gitignore").read_text(encoding="utf-8")
            self.assertIn("exports/", gi_text)
            self.assertIn(".trash/", gi_text)
            header_text = str(app.query_one("#binder-header").render())
            self.assertIn("[git]", header_text)

    async def test_tui_project_modal_links_switches_and_opens_storage_modal(self) -> None:
        init_external_project(self.repo_dir, root_dir=self.rocin_root)
        app = RocinApp(base_dir=self.repo_dir)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            self.assertEqual(app.workspace.base_dir, self.repo_dir)

            # Open Projects modal via Ctrl-K P
            await pilot.press("ctrl+k", "p")
            await pilot.pause()
            self.assertIsInstance(app.screen, ProjectModal)

            # Press S -> opens StorageModal
            await pilot.press("s")
            await pilot.pause()
            self.assertIsInstance(app.screen, StorageModal)
            await pilot.press("escape")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, StorageModal)


if __name__ == "__main__":
    unittest.main(verbosity=2)
