"""Tests verifying macOS .icloud evicted placeholder stubs never corrupt or crash Rocin/Scribe."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rocin.core import (
    Binder,
    compile_manuscript,
    create_project,
    icloud_placeholder_for,
    is_icloud_evicted,
)
from rocin.tui.app import RocinApp
from rocin.tui.editor import RocinEditor


def evict_to_icloud_stub(path: Path) -> Path:
    """Simulate macOS replacing a file with a binary .filename.icloud placeholder."""
    stub = icloud_placeholder_for(path)
    # Write binary plist-like bytes (invalid UTF-8) to ensure nothing tries to read it as text
    stub.write_bytes(b"bplist00\xff\xfe\x00\x01icloud-stub-data")
    path.unlink(missing_ok=True)
    return stub


class TestICloudStubs(unittest.IsolatedAsyncioTestCase):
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

    def test_evicted_files_do_not_clobber_prune_or_corrupt(self) -> None:
        ws = create_project("cloud-novel", root_dir=self.root)
        s1 = ws.create_note("Chapter One", template="scene")
        s2 = ws.create_note("Chapter Two", template="scene")
        c1 = ws.create_note("Kaelen", template="character")

        binder = Binder(ws)
        ch1 = binder.add_folder("Part I")
        for node in list(binder.draft):
            if node.node_type == "file":
                binder.move_into_folder(node.id, ch1.id)

        # Simulate iCloud offloading scene 2, character sheet, scratchpad, and a default template
        evict_to_icloud_stub(s2.path)
        evict_to_icloud_stub(c1.path)
        evict_to_icloud_stub(ws.scratchpad)
        evict_to_icloud_stub(ws.global_templates_dir / "entry.md")

        self.assertTrue(is_icloud_evicted(s2.path))
        self.assertTrue(is_icloud_evicted(ws.scratchpad))

        # Disable brctl download to simulate being offline
        with mock.patch("rocin.core.icloud.shutil.which", return_value=None):
            # 1) ws.init() must NOT recreate blank scratchpad.md or entry.md alongside stubs
            ws.init()
            self.assertFalse(ws.scratchpad.exists())
            self.assertFalse((ws.global_templates_dir / "entry.md").exists())

            # 2) Binder must NOT prune the evicted scene from Part I
            reloaded = Binder(ws)
            self.assertEqual(len(reloaded.draft), 1)
            self.assertEqual(len(reloaded.draft[0].children), 2)
            self.assertEqual(reloaded.draft[0].children[1].title, "Chapter Two")
            reloaded.save()

            # Reload again after save to confirm order survived permanently
            reloaded2 = Binder(ws)
            self.assertEqual(len(reloaded2.draft[0].children), 2)

            # 3) iter_notes() surfaces evicted notes cleanly without crashing on binary plist bytes
            notes = ws.iter_notes()
            evicted_paths = {n.path.resolve() for n in notes if n.evicted}
            self.assertIn(s2.path.resolve(), evicted_paths)
            self.assertIn(c1.path.resolve(), evicted_paths)

            # 4) discover_templates() still sees evicted entry.md
            self.assertIn("entry", ws.discover_templates())

            # 5) append_quick() refuses to clobber evicted scratchpad.md
            with self.assertRaises(RuntimeError):
                ws.append_quick("Offline note")

            # 6) compile_manuscript() refuses to silently omit evicted Chapter Two
            with self.assertRaises(RuntimeError) as ctx:
                compile_manuscript(ws, fmt="markdown")
            self.assertIn("Chapter Two", str(ctx.exception))

            # 7) unique_target_path() avoids colliding with an evicted file
            unique = ws.unique_target_path(s2.path.parent, s2.path.stem)
            self.assertNotEqual(unique, s2.path)

    async def test_tui_launches_and_handles_evicted_binder_items_gracefully(self) -> None:
        ws = create_project("cloud-tui", root_dir=self.root)
        s1 = ws.create_note("Local Scene", template="scene")
        s2 = ws.create_note("Cloud Scene", template="scene")
        Binder(ws).save()
        evict_to_icloud_stub(s2.path)

        with mock.patch("rocin.core.icloud.shutil.which", return_value=None):
            app = RocinApp(project="cloud-tui")
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause()
                editor = app.query_one("#main-editor", RocinEditor)
                # Opens the locally available scene cleanly
                self.assertEqual(editor.file_path.resolve(), s1.path.resolve())
                # Attempting to open the evicted scene while offline doesn't crash or clobber it
                app._open_in_main(s2.path)
                self.assertFalse(s2.path.exists())
                self.assertEqual(editor.file_path.resolve(), s1.path.resolve())

    def test_get_root_dir_falls_back_to_local_dir_without_icloud(self) -> None:
        from rocin.core import workspace as ws_mod

        fake_icloud = self.root / "missing-icloud"
        fake_default = fake_icloud / "Scribe"
        fake_local = self.root / "Rocin"

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ROCIN_DIR", None)
            os.environ.pop("SCRIBE_DIR", None)
            with (
                mock.patch.object(ws_mod, "ICLOUD_DOCS_DIR", fake_icloud),
                mock.patch.object(ws_mod, "DEFAULT_ROOT_DIR", fake_default),
                mock.patch.object(ws_mod, "LOCAL_FALLBACK_ROOT_DIR", fake_local),
            ):
                # Without iCloud Drive, automatically falls back to ~/Rocin
                self.assertEqual(ws_mod.get_root_dir(), fake_local)

                # Once iCloud Drive exists (macOS with iCloud enabled), uses iCloud Drive/Scribe
                fake_icloud.mkdir(parents=True)
                self.assertEqual(ws_mod.get_root_dir(), fake_default)

                # Explicit ROCIN_DIR always takes precedence
                os.environ["ROCIN_DIR"] = str(self.root / "custom")
                self.assertEqual(ws_mod.get_root_dir(), self.root / "custom")

    def test_dataless_fileprovider_and_offline_timeout_never_crash_config_or_notes(self) -> None:
        import errno
        from types import SimpleNamespace
        from rocin.core import icloud as icloud_mod
        from rocin.core import load_config

        ws = create_project("dataless-test", root_dir=self.root)
        note = ws.create_note("Offline Scene", template="scene")
        cfg_path = self.root / "config.yaml"
        cfg_path.write_text("theme: sepia-night\n", encoding="utf-8")

        real_lstat = os.lstat

        def fake_lstat(p):
            st = real_lstat(p)
            if Path(p) in (cfg_path, note.path, ws.binder_path):
                return SimpleNamespace(
                    st_flags=icloud_mod.SF_DATALESS,
                    st_mtime=st.st_mtime,
                    st_mtime_ns=st.st_mtime_ns,
                    st_size=st.st_size,
                    st_mode=st.st_mode,
                )
            return st

        with (
            mock.patch.object(icloud_mod.os, "lstat", side_effect=fake_lstat),
            mock.patch.object(icloud_mod, "materialize_icloud_file", return_value=False),
            mock.patch("rocin.core.workspace.materialize_icloud_file", return_value=False),
            mock.patch("rocin.core.binder.materialize_icloud_file", return_value=False),
        ):
            self.assertTrue(is_icloud_evicted(cfg_path))
            self.assertTrue(is_icloud_evicted(note.path))

            # load_config falls back to defaults cleanly without blocking/crashing
            cfg = load_config(self.root)
            self.assertEqual(cfg["theme"], "paper")

            # load_note marks dataless file evicted without FileNotFoundError on missing .icloud stub
            loaded = ws.load_note(note.path)
            self.assertTrue(loaded.evicted)

            # Binder.load survives dataless binder.yaml cleanly
            binder = Binder(ws)
            self.assertIsInstance(binder.draft, list)

        # Even if an unflagged iCloud read stalls with Errno 60 TimeoutError, load_config & load_note survive
        with mock.patch.object(
            Path, "read_text", side_effect=TimeoutError(errno.ETIMEDOUT, "Operation timed out")
        ):
            cfg2 = load_config(self.root)
            self.assertEqual(cfg2["theme"], "paper")
            ws.invalidate_cache()
            loaded2 = ws.load_note(note.path)
            self.assertTrue(loaded2.evicted)


if __name__ == "__main__":
    unittest.main(verbosity=2)
