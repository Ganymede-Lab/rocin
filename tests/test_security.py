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


if __name__ == "__main__":
    unittest.main(verbosity=2)
