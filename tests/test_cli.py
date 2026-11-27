"""End-to-end tests for the unified `scribe` CLI."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from rocin.cli import main as scribe_main


def invoke_cli(argv: list[str], root_dir: Path) -> tuple[int, str, str]:
    old_rocin = os.environ.get("ROCIN_DIR")
    old_scribe = os.environ.get("SCRIBE_DIR")
    os.environ["ROCIN_DIR"] = str(root_dir)
    os.environ.pop("SCRIBE_DIR", None)
    out = io.StringIO()
    err = io.StringIO()
    code = 0
    try:
        with redirect_stdout(out), redirect_stderr(err):
            try:
                scribe_main(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
    finally:
        if old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = old_rocin
        if old_scribe is not None:
            os.environ["SCRIBE_DIR"] = old_scribe
    return code, out.getvalue(), err.getvalue()


class TestScribeCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Scribe"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_help_does_not_create_workspace(self) -> None:
        code, out, _ = invoke_cli(["--help"], self.root)
        self.assertEqual(code, 0)
        self.assertIn("scribe", out)
        self.assertFalse(self.root.exists())

    def test_custom_yaml_set_and_where_query(self) -> None:
        code, _, err = invoke_cli(
            [
                "new",
                "Gate Watch",
                ":scene",
                ":Draft",
                "--set",
                "pov=Kaelen",
                "--set",
                "status=draft",
                "--no-edit",
            ],
            self.root,
        )
        self.assertEqual(code, 0, err)

        code2, _, err2 = invoke_cli(
            [
                "new",
                "Council Hall",
                ":scene",
                "--set",
                "pov=Mira",
                "--set",
                "status=revised",
                "--no-edit",
            ],
            self.root,
        )
        self.assertEqual(code2, 0, err2)

        code_w, out_w, _ = invoke_cli(["list", "--where", "pov=kaelen"], self.root)
        self.assertEqual(code_w, 0)
        self.assertIn("Gate Watch", out_w)
        self.assertNotIn("Council Hall", out_w)

        # Case-insensitive tag filter still works
        code_t, out_t, _ = invoke_cli(["list", "draft"], self.root)
        self.assertEqual(code_t, 0)
        self.assertIn("Gate Watch", out_t)

    def test_projects_templates_snapshots_and_compile_via_cli(self) -> None:
        code, out, err = invoke_cli(["projects", "new", "iron-winter"], self.root)
        self.assertEqual(code, 0, err)
        self.assertIn("iron-winter", out)

        code_t, _, err_t = invoke_cli(
            ["-p", "iron-winter", "templates", "new", "location", "--no-edit"],
            self.root,
        )
        self.assertEqual(code_t, 0, err_t)

        code_n, _, err_n = invoke_cli(
            ["-p", "iron-winter", "new", "Blackspire", "-t", "location", ":north", "--no-edit"],
            self.root,
        )
        self.assertEqual(code_n, 0, err_n)

        code_s, _, err_s = invoke_cli(
            ["-p", "iron-winter", "new", "Opening Scene", "--no-edit"],
            self.root,
        )
        self.assertEqual(code_s, 0, err_s)

        code_snap, out_snap, err_snap = invoke_cli(
            ["-p", "iron-winter", "snapshot", "Opening", "-l", "v1"],
            self.root,
        )
        self.assertEqual(code_snap, 0, err_snap)
        self.assertIn("Snapshot created", out_snap)

        code_snaps, out_snaps, _ = invoke_cli(
            ["-p", "iron-winter", "snapshots", "Opening"],
            self.root,
        )
        self.assertEqual(code_snaps, 0)
        self.assertIn("v1", out_snaps)

        code_c, out_c, err_c = invoke_cli(
            ["-p", "iron-winter", "compile", "-f", "html"],
            self.root,
        )
        self.assertEqual(code_c, 0, err_c)
        self.assertIn(".html", out_c)

    def test_emdash_preserves_positional_quick_note(self) -> None:
        code, _, err = invoke_cli(["quick", "— a passing thought", ":idea"], self.root)
        self.assertEqual(code, 0, err)
        scratch = (self.root / "scratchpad.md").read_text(encoding="utf-8")
        self.assertIn("— a passing thought", scratch)


if __name__ == "__main__":
    unittest.main(verbosity=2)
