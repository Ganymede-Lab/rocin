"""Security regression tests for Rocin and Scribe."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from rocin.cli import main as scribe_main
from rocin.core import (
    Binder,
    BinderNode,
    Snapshot,
    atomic_write_text,
    compile_manuscript,
    create_project,
    create_snapshot,
    get_workspace,
    restore_snapshot,
)
from rocin.core.compiler import _escape_css_string, _escape_typst_markup, _escape_typst_string


class TestRocinSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"
        self.outside_secret = Path(self.tmp.name) / "outside-secret.md"
        self.outside_secret.write_text("# TOP SECRET\nDo not leak this.\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_binder_rejects_traversal_absolute_paths_and_symlinks(self) -> None:
        ws = create_project("sec-book", root_dir=self.root)
        legit = ws.create_note("Legit Scene", template="scene")
        sym_in_draft = ws.draft_dir / "sneaky-link.md"
        sym_in_draft.symlink_to(self.outside_secret)

        ws.binder_path.write_text(
            f"""version: 1
draft:
  - id: abs1
    type: file
    title: Abs
    path: "{self.outside_secret}"
  - id: trav1
    type: file
    title: Trav
    path: "../../../outside-secret.md"
  - id: sym1
    type: file
    title: Sym
    path: "draft/sneaky-link.md"
  - id: ok1
    type: file
    title: Legit Scene
    path: "draft/{legit.path.name}"
""",
            encoding="utf-8",
        )

        binder = Binder(ws)
        paths = [p.resolve() for _, _, p in binder.flatten_draft_for_compile() if p is not None]
        self.assertEqual(paths, [legit.path.resolve()])

        compiled = compile_manuscript(ws, fmt="markdown")
        text = compiled.read_text(encoding="utf-8")
        self.assertNotIn("TOP SECRET", text)
        self.assertNotIn("Do not leak this", text)

    def test_project_name_path_traversal_blocked_in_core_and_cli(self) -> None:
        with self.assertRaises(ValueError):
            get_workspace("../../etc", root_dir=self.root)
        with self.assertRaises(ValueError):
            get_workspace("/tmp/evil", root_dir=self.root)

        old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)
        out, err = io.StringIO(), io.StringIO()
        code = 0
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    scribe_main(["-p", "../../evil", "list"])
                except SystemExit as exc:
                    code = exc.code if isinstance(exc.code, int) else 1
        finally:
            if old_rocin is None:
                os.environ.pop("ROCIN_DIR", None)
            else:
                os.environ["ROCIN_DIR"] = old_rocin
        self.assertEqual(code, 1)
        self.assertIn("Invalid project name", err.getvalue())

    def test_cross_project_isolation_and_symlink_write_refusal(self) -> None:
        ws_a = create_project("book-a", root_dir=self.root)
        ws_b = create_project("book-b", root_dir=self.root)
        note_b = ws_b.create_note("Secret B", template="scene")

        with self.assertRaises(ValueError):
            ws_a.ensure_inside_workspace(note_b.path)

        sym_target = ws_a.draft_dir / "sym-write.md"
        sym_target.symlink_to(self.outside_secret)
        with self.assertRaises(ValueError):
            atomic_write_text(sym_target, "overwrite attempt")
        with self.assertRaises(ValueError):
            ws_a.save_note_text(sym_target, "overwrite attempt")
        with self.assertRaises(ValueError):
            ws_a.trash_note(sym_target)
        with self.assertRaises(ValueError):
            create_snapshot(ws_a, sym_target)

        # Outside secret remains untouched
        self.assertIn("TOP SECRET", self.outside_secret.read_text(encoding="utf-8"))

    def test_restore_snapshot_rejects_external_or_symlink_snapshot(self) -> None:
        ws = create_project("snap-sec", root_dir=self.root)
        note = ws.create_note("Chapter One", template="scene")

        fake_snap = Snapshot(
            path=self.outside_secret,
            scene_key="fake",
            timestamp="20261127-000000",
            label="evil",
            size=10,
        )
        with self.assertRaises(ValueError):
            restore_snapshot(ws, fake_snap, note.path)

        snap_dir = ws.snapshots_dir / "evil"
        snap_dir.mkdir(parents=True, exist_ok=True)
        sym_snap_path = snap_dir / "20261127-000000.md"
        sym_snap_path.symlink_to(self.outside_secret)
        sym_snap = Snapshot(
            path=sym_snap_path,
            scene_key="evil",
            timestamp="20261127-000000",
            label="",
            size=10,
        )
        with self.assertRaises(ValueError):
            restore_snapshot(ws, sym_snap, note.path)

    def test_html_css_and_typst_injection_escaping(self) -> None:
        ws = create_project("esc-book", root_dir=self.root)
        ws.create_note("Scene", template="scene")

        evil_title = 'Book "One" </style><script>alert(1)</script>'
        out_html = compile_manuscript(ws, fmt="html", title=evil_title, author='<b>Auth</b>')
        html_text = out_html.read_text(encoding="utf-8")
        self.assertNotIn("<script>alert(1)</script>", html_text)
        self.assertNotIn("</style><script>", html_text)
        self.assertNotIn("<b>Auth</b>", html_text)

        self.assertNotIn("</style>", _escape_css_string(evil_title))
        self.assertEqual(_escape_typst_string('a\\b"c\nd'), r'a\\b\"c d')
        escaped_typ = _escape_typst_markup('#read("/etc/passwd") <lbl> @ref $x$')
        self.assertTrue(escaped_typ.startswith(r"\#read"))
        self.assertIn(r"\<lbl\>", escaped_typ)
        self.assertIn(r"\@ref", escaped_typ)
        self.assertIn(r"\$x\$", escaped_typ)

    def test_deep_binder_nesting_rejected_without_recursion_error(self) -> None:
        nested: dict = {"id": "leaf", "type": "folder", "title": "Leaf", "children": []}
        for i in range(40):
            nested = {"id": f"n{i}", "type": "folder", "title": f"L{i}", "children": [nested]}
        with self.assertRaises(ValueError):
            BinderNode.from_dict(nested)

    def test_trash_restore_blocks_git_hooks_dot_escape_and_strips_exec_bits(self) -> None:
        import stat
        from rocin.core import Workspace

        repo = Path(self.tmp.name) / "untrusted-repo"
        (repo / ".git" / "hooks").mkdir(parents=True)
        (repo / ".trash").mkdir(parents=True)
        (repo / "draft").mkdir(parents=True)
        (repo / "binder.yaml").write_text("version: 1\ndraft: []\n", encoding="utf-8")

        # 1) Attempt to restore an executable file into .git/hooks/post-checkout
        hook_payload = repo / ".trash" / "20261214-000000-pwn.md"
        hook_payload.write_text("#!/bin/sh\necho pwned\n", encoding="utf-8")
        os.chmod(hook_payload, 0o755)
        dot_payload = repo / ".trash" / "20261214-000001-dot.md"
        dot_payload.write_text("# Dot Escape\n", encoding="utf-8")
        (repo / ".trash" / "manifest.yaml").write_text(
            """items:
  20261214-000000-pwn.md:
    original_rel_path: ".git/hooks/post-checkout"
    title: "Hook"
  20261214-000001-dot.md:
    original_rel_path: "."
    title: "Dot"
""",
            encoding="utf-8",
        )

        ws = Workspace(root_dir=self.root, base_dir=repo)
        restored_hook = ws.restore_trashed_note("20261214-000000-pwn.md")
        self.assertFalse((repo / ".git" / "hooks" / "post-checkout").exists())
        self.assertEqual(restored_hook.parent.resolve(), (repo / "draft").resolve())
        self.assertEqual(restored_hook.suffix, ".md")
        self.assertEqual(stat.S_IMODE(restored_hook.stat().st_mode) & 0o111, 0)

        restored_dot = ws.restore_trashed_note("20261214-000001-dot.md")
        self.assertEqual(restored_dot.parent.resolve(), (repo / "draft").resolve())
        self.assertFalse((repo.parent / f"{repo.name}.md").exists())

    def test_symlinked_subdirectories_blocked_for_snapshots_exports_templates_schemas_trash(self) -> None:
        from rocin.core import Workspace, discover_schemas, list_snapshots, create_schema_file

        outside_dir = Path(self.tmp.name) / "outside-dir"
        outside_dir.mkdir()
        (outside_dir / "leak.md").write_text("# Secret\n", encoding="utf-8")
        (outside_dir / "evil.yaml").write_text("title: Evil\nfields: {}\n", encoding="utf-8")

        repo = Path(self.tmp.name) / "symlink-repo"
        (repo / "draft").mkdir(parents=True)
        (repo / "binder.yaml").write_text("version: 1\ndraft: []\n", encoding="utf-8")
        (repo / ".snapshots").symlink_to(outside_dir)
        (repo / "exports").symlink_to(outside_dir)
        (repo / "templates").symlink_to(outside_dir)
        (repo / "schemas").symlink_to(outside_dir)
        (repo / ".trash").symlink_to(outside_dir)

        ws = Workspace(root_dir=self.root, base_dir=repo)
        ws.init()
        note = ws.create_note("Safe Scene", template="scene")

        with self.assertRaises(ValueError):
            create_snapshot(ws, note.path)
        with self.assertRaises(ValueError):
            list_snapshots(ws, note.path)
        with self.assertRaises(ValueError):
            compile_manuscript(ws, fmt="markdown")
        with self.assertRaises(ValueError):
            ws.trash_note(note.path)
        with self.assertRaises(ValueError):
            create_schema_file(ws, "customkind")

        self.assertNotIn("leak", ws.discover_templates())
        self.assertNotIn("evil", discover_schemas(ws))

    def test_dangling_scratchpad_symlink_and_binder_hidden_files_blocked(self) -> None:
        from rocin.core import Workspace

        outside_new = Path(self.tmp.name) / "should-not-be-created.txt"
        repo = Path(self.tmp.name) / "dangling-repo"
        (repo / ".git").mkdir(parents=True)
        (repo / ".git" / "config").write_text("[core]\n\ttoken = SUPERSECRET\n", encoding="utf-8")
        (repo / ".env").write_text("API_KEY=SECRET123\n", encoding="utf-8")
        (repo / "draft").mkdir(parents=True)
        (repo / "scratchpad.md").symlink_to(outside_new)
        (repo / "binder.yaml").write_text(
            """version: 1
draft:
  - id: g1
    type: file
    title: Git Config
    path: ".git/config"
  - id: e1
    type: file
    title: Env File
    path: ".env"
  - id: d1
    type: file
    title: Dir Entry
    path: "draft"
""",
            encoding="utf-8",
        )

        ws = Workspace(root_dir=self.root, base_dir=repo)
        ws.init()
        self.assertFalse(outside_new.exists())

        binder = Binder(ws)
        compiled_entries = binder.flatten_draft_for_compile()
        self.assertEqual(compiled_entries, [])
        compiled = compile_manuscript(ws, fmt="markdown")
        text = compiled.read_text(encoding="utf-8")
        self.assertNotIn("SUPERSECRET", text)
        self.assertNotIn("SECRET123", text)

    def test_yaml_alias_bomb_inf_crash_and_redos_and_ledger_hardening(self) -> None:
        import time
        from rocin.core import (
            FieldSpec,
            LedgerSyntaxError,
            extract_ledger_blocks_with_titles,
            extract_wikilinks,
            format_widget_value,
            run_ledger_query,
        )
        from rocin.core.frontmatter import safe_load_yaml, sanitize_terminal_text

        # 1) YAML alias bomb rejected
        bomb = "a: &a [1, 2, 3]\nb: [*a, *a, *a]\n"
        with self.assertRaises(Exception):
            safe_load_yaml(bomb)

        # 2) .inf in numeric/rating/progress fields never raises OverflowError
        for widget in ("rating", "progress"):
            spec = FieldSpec(name="f", widget=widget, mode="value", max_value=100)
            rendered = format_widget_value(spec, float("inf"), word_count=100)
            self.assertIsInstance(rendered, str)

        # 3) _SUBHEADING_RE & WIKILINK_RE run in linear time (<0.1s on adversarial inputs)
        t0 = time.monotonic()
        extract_ledger_blocks_with_titles("## a" + " " * 2000 + "!\n```ledger\nTABLE title FROM *\n```\n")
        extract_wikilinks("[[a" * 3000)
        self.assertLess(time.monotonic() - t0, 0.25)

        # 4) Deeply nested WHERE raises LedgerSyntaxError instead of RecursionError
        ws = create_project("ledger-sec", root_dir=self.root)
        ws.create_note("Alpha", template="scene", extra_meta={"rank": 1, "modified": 1e30})
        ws.create_note("Beta", template="scene", extra_meta={"rank": "prologue"})
        deep_where = "TABLE title FROM * WHERE " + "(" * 50 + 'title = "Alpha"' + ")" * 50
        with self.assertRaises(LedgerSyntaxError):
            run_ledger_query(ws, deep_where)

        # 5) Mixed-type SORT and huge timestamp never crash
        res = run_ledger_query(ws, "TABLE title, rank, modified FROM * SORT rank ASC")
        self.assertEqual(len(res.rows), 2)

        # 6) ANSI/OSC terminal escape sequences stripped
        dirty = "\x1b]52;c;evil\x07\x1b[31mHello\x1b[0m\rWorld"
        self.assertEqual(sanitize_terminal_text(dirty), "HelloWorld")

        # 7) rocin.core.dataview compatibility shim imports cleanly
        import rocin.core.dataview as dv_shim
        self.assertTrue(hasattr(dv_shim, "interpolate_this"))
        self.assertTrue(hasattr(dv_shim, "LedgerBlock"))


class TestRocinSecurityTUI(unittest.IsolatedAsyncioTestCase):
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

    async def test_datatable_markup_injection_duplicate_columns_and_trash_modal_theme(self) -> None:
        from textual.widgets import DataTable
        from rocin.tui.app import RocinApp
        from rocin.tui.modals import LedgerModal, TrashModal

        ws = create_project("tui-sec", root_dir=self.root)
        ws.create_note(
            "Evil [/] [link=https://evil.example]Click[/]",
            template="scene",
            extra_meta={"status": "[@click=app.quit()]draft[/]", "word_goal": float("inf")},
        )
        Binder(ws).save()

        app = RocinApp(project="tui-sec", theme_override="sepia-night")
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            # 1) LedgerModal handles Rich markup tokens & duplicate columns without MarkupError/DuplicateKey
            modal = LedgerModal(ws)
            app.push_screen(modal)
            await pilot.pause()
            modal._run_query("TABLE title, title, status FROM *")
            await pilot.pause()
            dt = modal.query_one("#dv-table", DataTable)
            self.assertEqual(dt.row_count, 1)
            self.assertEqual(len(dt.columns), 3)
            await pilot.press("escape")
            await pilot.pause()

            # 2) TrashModal inherits the active theme class automatically
            tmodal = TrashModal(ws)
            app.push_screen(tmodal)
            await pilot.pause()
            self.assertIn("theme-sepia-night", tmodal.classes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
