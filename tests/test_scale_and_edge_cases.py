"""Scale, caching, corrupted YAML recovery, and Unicode/accented prose tests."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from rocin.core import (
    Binder,
    compile_manuscript,
    create_project,
    discover_schemas,
    find_backlinks,
    run_ledger_query,
)


class TestScaleAndEdgeCases(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._old_rocin = os.environ.get("ROCIN_DIR")
        os.environ["ROCIN_DIR"] = str(self.root)

    def tearDown(self) -> None:
        if self._old_rocin is None:
            os.environ.pop("ROCIN_DIR", None)
        else:
            os.environ["ROCIN_DIR"] = self._old_rocin
        self._tmp.cleanup()

    def test_workspace_mtime_note_cache_hits_and_invalidates(self) -> None:
        ws = create_project("cache-book", root_dir=self.root)
        n1 = ws.create_note("First Scene", template="scene")
        ws.create_note("Second Scene", template="scene")

        ws.invalidate_cache()
        ws._cache_hits = 0
        ws._cache_misses = 0

        first_pass = ws.iter_notes()
        self.assertEqual(len(first_pass), 2)
        self.assertEqual(ws._cache_misses, 2)
        self.assertEqual(ws._cache_hits, 0)

        # Second pass hits the in-memory cache with zero re-parses
        second_pass = ws.iter_notes()
        self.assertEqual(len(second_pass), 2)
        self.assertEqual(ws._cache_misses, 2)
        self.assertEqual(ws._cache_hits, 2)

        # Mutating returned note.meta does not poison the cache
        second_pass[0].meta["status"] = "MUTATED_IN_MEMORY"
        third_pass = ws.iter_notes()
        self.assertNotEqual(third_pass[0].meta.get("status"), "MUTATED_IN_MEMORY")

        # Updating on disk invalidates and re-reads fresh content
        ws.update_note_fields(n1.path, {"status": "final"})
        refreshed = ws.load_note(n1.path)
        self.assertEqual(refreshed.meta.get("status"), "final")

        # Trashing prunes deleted file from cache
        ws.trash_note(n1.path)
        after_trash = ws.iter_notes()
        self.assertEqual(len(after_trash), 1)
        self.assertEqual(len(ws._note_cache), 1)

    def test_oversized_note_is_not_cached_and_loads_at_size_limit(self) -> None:
        ws = create_project("size-limit-book", root_dir=self.root)
        path = ws.draft_dir / "size-limit.md"
        content = "---\ntitle: Recovered\n---\nText\n"

        with mock.patch("rocin.core.workspace.MAX_NOTE_BYTES", len(content.encode("utf-8"))):
            path.write_text(content + "x", encoding="utf-8")
            oversized = ws.load_note(path)
            self.assertTrue(oversized.evicted)
            self.assertNotIn(path.resolve(), ws._note_cache)

            path.write_text(content, encoding="utf-8")
            recovered = ws.load_note(path)
            self.assertFalse(recovered.evicted)
            self.assertEqual(recovered.title, "Recovered")
            self.assertEqual(recovered.body.strip(), "Text")

    def test_500_note_workspace_scale_query_backlinks_and_compile(self) -> None:
        ws = create_project("epic-500", root_dir=self.root)
        hero = ws.create_note("Don Quixote", template="character")

        # Create 500 scenes quickly on disk
        for idx in range(500):
            status = "revise" if idx % 5 == 0 else "draft"
            pov = "Don Quixote" if idx % 2 == 0 else "Sancho Panza"
            link_text = "Riding with [[Don Quixote]] across the plain." if idx < 20 else "Quiet road ahead."
            p = ws.draft_dir / f"scene-{idx:04d}.md"
            p.write_text(
                f"---\ntype: scene\ntitle: Scene {idx:04d}\nstatus: {status}\n"
                f"pov: {pov}\nact: {(idx % 3) + 1}\n---\n\n# Scene {idx:04d}\n\n{link_text}\n",
                encoding="utf-8",
            )

        t0 = time.monotonic()
        notes = ws.iter_notes()
        cold_elapsed = time.monotonic() - t0
        self.assertEqual(len(notes), 501)  # 500 scenes + 1 character

        # Cached Ledger query across 501 notes should be very fast
        t1 = time.monotonic()
        res = run_ledger_query(
            ws,
            'TABLE title, status, pov FROM draft WHERE status = "revise" AND pov = "Don Quixote" SORT title ASC LIMIT 25',
        )
        query_elapsed = time.monotonic() - t1
        self.assertEqual(len(res.rows), 25)
        self.assertLess(cold_elapsed, 10.0)
        self.assertLess(query_elapsed, 3.0)

        # Backlinks finds all 250 YAML + prose links to Don Quixote without choking
        backlinks = find_backlinks(ws, hero)
        self.assertGreaterEqual(len(backlinks), 250)

        # Compile large Binder to Markdown cleanly
        out_md = compile_manuscript(ws, fmt="markdown", title="Epic 500")
        compiled = out_md.read_text(encoding="utf-8")
        self.assertIn("# Epic 500", compiled)
        self.assertIn("Scene 0499", compiled)

    def test_corrupted_yaml_frontmatter_binder_and_schema_recovery(self) -> None:
        ws = create_project("corrupt-yaml", root_dir=self.root)

        # Malformed YAML frontmatter in a note
        bad_note = ws.draft_dir / "bad-yaml.md"
        bad_note.write_text(
            "---\nbroken_list: [unclosed bracket\nstatus: : : broken\n\tbad_indent: true\n---\n\n# Safe Body\n\nStill readable.\n",
            encoding="utf-8",
        )
        loaded = ws.load_note(bad_note)
        self.assertIn("Still readable.", loaded.body)
        self.assertEqual(loaded.title, "Safe Body")

        # Corrupted binder.yaml recovers gracefully via auto-discovery
        ws.binder_path.write_text("draft: [{{not valid yaml:::\n", encoding="utf-8")
        binder = Binder(ws)
        self.assertTrue(any(n.path == "draft/bad-yaml.md" for n in binder.draft))

        # Corrupted custom schema YAML is ignored without crashing schema discovery
        bad_schema = ws.base_dir / "schemas" / "broken.yaml"
        bad_schema.parent.mkdir(parents=True, exist_ok=True)
        bad_schema.write_text("title: [broken\nfields: {{{", encoding="utf-8")
        schemas = discover_schemas(ws)
        self.assertIn("scene", schemas)

    def test_unicode_and_accented_prose_roundtrip_links_and_compile(self) -> None:
        ws = create_project("unicode-mancha", root_dir=self.root)
        lady = ws.create_note("Dulcinea del Toboso — Señora", template="character")
        scene = ws.create_note("El Rocín de España", template="scene")
        prose = (
            "---\n"
            "type: scene\n"
            "title: \"El Rocín de España\"\n"
            "status: revise\n"
            "pov: \"Dulcinea del Toboso — Señora\"\n"
            "tags: :español :crónica\n"
            "---\n\n"
            "# El Rocín de España\n\n"
            "“En un lugar de la Mancha” — murmured [[Dulcinea del Toboso — Señora]] "
            "beneath the windmills (風車 · 🌙).\n"
        )
        ws.save_note_text(scene.path, prose)

        reloaded = ws.load_note(scene.path)
        self.assertEqual(reloaded.title, "El Rocín de España")
        self.assertIn("“En un lugar de la Mancha”", reloaded.body)
        self.assertIn("風車 · 🌙", reloaded.body)

        # Ledger query & backlinks handle full Unicode cleanly
        res = run_ledger_query(ws, 'TABLE title, pov FROM draft WHERE pov CONTAINS "Señora"')
        self.assertEqual(len(res.rows), 1)
        self.assertEqual(res.rows[0].note.title, "El Rocín de España")

        backlinks = find_backlinks(ws, lady)
        self.assertGreaterEqual(len(backlinks), 1)

        # SMF HTML compile preserves UTF-8 accents & characters safely
        html_out = compile_manuscript(ws, fmt="html", title="Crónica de La Mancha", author="M. de Cervantes")
        html_text = html_out.read_text(encoding="utf-8")
        self.assertIn("El Rocín de España", html_text)
        self.assertIn("風車 · 🌙", html_text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
