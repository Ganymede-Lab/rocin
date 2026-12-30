"""Project-wide literal Find & Replace with preview, frontmatter scope, and snapshot safety."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from rocin.core.frontmatter import split_frontmatter
from rocin.core.snapshots import create_snapshot
from rocin.core.workspace import Note, Workspace


@dataclass
class ReplaceMatch:
    note: Note
    match_count: int
    previews: list[tuple[int, str]]  # (1-based line number, trimmed line snippet)


@dataclass
class ReplaceSummary:
    files_changed: int
    replacements: int
    snapshots_created: int
    modified_paths: list[Path]
    errors: list[str] = field(default_factory=list)


def _compile_literal_pattern(needle: str, case_sensitive: bool) -> re.Pattern[str]:
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(re.escape(needle), flags)


def _iter_scoped_notes(workspace: Workspace, scope: str = "all") -> list[Note]:
    notes = [n for n in workspace.iter_notes() if not n.evicted]
    clean_scope = scope.strip().lower()
    if clean_scope == "draft":
        notes = [
            n
            for n in notes
            if n.kind in ("scene", "entry")
            or n.rel_path.lower().startswith(("draft/", "entries/"))
        ]
    notes.sort(key=lambda n: n.rel_path.lower())
    return notes


def _searchable_segment(content: str, include_frontmatter: bool) -> tuple[str, str, int]:
    """Return (prefix_untouched, target_text, line_offset)."""
    if include_frontmatter:
        return "", content, 0
    fm_match, body = split_frontmatter(content)
    if fm_match is None:
        return "", content, 0
    # Slice by remaining body length rather than fm_match.end() so leading UTF-8 BOM
    # stripped by split_frontmatter() never causes an off-by-one frontmatter truncation.
    prefix_len = len(content) - len(body)
    prefix = content[:prefix_len]
    line_offset = prefix.count("\n")
    return prefix, body, line_offset


def preview_project_replace(
    workspace: Workspace,
    needle: str,
    *,
    case_sensitive: bool = False,
    include_frontmatter: bool = False,
    scope: str = "all",
    max_previews_per_note: int = 3,
) -> list[ReplaceMatch]:
    """Scan workspace notes for literal matches without mutating any files."""
    if not needle:
        return []
    pattern = _compile_literal_pattern(needle, case_sensitive)
    results: list[ReplaceMatch] = []

    for note in _iter_scoped_notes(workspace, scope=scope):
        _, target, line_offset = _searchable_segment(note.content, include_frontmatter)
        matches = list(pattern.finditer(target))
        if not matches:
            continue

        previews: list[tuple[int, str]] = []
        seen_lines: set[int] = set()
        for m in matches:
            rel_line = target.count("\n", 0, m.start())
            abs_line = line_offset + rel_line + 1
            if abs_line in seen_lines:
                continue
            seen_lines.add(abs_line)
            line_start = target.rfind("\n", 0, m.start()) + 1
            line_end = target.find("\n", m.end())
            if line_end == -1:
                line_end = len(target)
            snippet = target[line_start:line_end].strip()
            if len(snippet) > 90:
                snippet = snippet[:87] + "..."
            previews.append((abs_line, snippet))
            if len(previews) >= max_previews_per_note:
                break

        results.append(ReplaceMatch(note=note, match_count=len(matches), previews=previews))
    return results


def apply_project_replace(
    workspace: Workspace,
    needle: str,
    replacement: str,
    *,
    case_sensitive: bool = False,
    include_frontmatter: bool = False,
    scope: str = "all",
    create_snapshots: bool = True,
) -> ReplaceSummary:
    """Apply literal replacement across matched notes, snapshotting each file before editing."""
    if not needle:
        return ReplaceSummary(0, 0, 0, [])

    pattern = _compile_literal_pattern(needle, case_sensitive)
    files_changed = 0
    total_replacements = 0
    snapshots_created = 0
    modified_paths: list[Path] = []
    errors: list[str] = []

    for note in _iter_scoped_notes(workspace, scope=scope):
        prefix, target, _ = _searchable_segment(note.content, include_frontmatter)
        updated_target, count = pattern.subn(lambda _m: replacement, target)
        if count <= 0:
            continue
        try:
            if create_snapshots:
                create_snapshot(workspace, note.path, label="pre-replace")
                snapshots_created += 1
            workspace.save_note_text(note.path, prefix + updated_target)
        except (OSError, ValueError) as exc:
            errors.append(f"{note.rel_path}: {exc}")
            continue
        files_changed += 1
        total_replacements += count
        modified_paths.append(note.path)

    return ReplaceSummary(
        files_changed=files_changed,
        replacements=total_replacements,
        snapshots_created=snapshots_created,
        modified_paths=modified_paths,
        errors=errors,
    )
