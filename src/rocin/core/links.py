"""Wiki-link parsing, cursor link resolution, and bidirectional backlink indexing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rocin.core.schemas import resolve_schema_for_note
from rocin.core.workspace import Note, Workspace, slugify

WIKILINK_RE = re.compile(r"\[\[([^\[\]|\r\n]+?)(?:\|([^\[\]\r\n]+))?\]\]")

BACKLINK_SKIP_YAML_KEYS = {
    "type",
    "title",
    "name",
    "date",
    "created",
    "tags",
    "status",
    "papyrus",
    "synopsis",
}


@dataclass
class WikiLink:
    target: str
    alias: str | None
    line_no: int
    snippet: str
    via: str = "wikilink"  # "wikilink" or "yaml:<field>"
    resolved_note: Note | None = None


@dataclass
class Backlink:
    source_note: Note
    via: str  # "wikilink" or "yaml:<field>"
    snippet: str


def extract_wikilinks(text: str) -> list[WikiLink]:
    """Extract all [[Target]] and [[Target|Alias]] links from Markdown text."""
    found: list[WikiLink] = []
    for line_idx, line in enumerate(text.splitlines(), start=1):
        snippet = line.strip()[:100]
        for match in WIKILINK_RE.finditer(line):
            target = match.group(1).strip()
            alias = match.group(2).strip() if match.group(2) else None
            if target:
                found.append(
                    WikiLink(
                        target=target,
                        alias=alias,
                        line_no=line_idx,
                        snippet=snippet,
                        via="wikilink",
                    )
                )
    return found


def wikilink_at_cursor(text: str, row: int, col: int) -> str | None:
    """Return the [[Target]] under (row, col), or the nearest [[Target]] on that line."""
    lines = text.splitlines()
    if row < 0 or row >= len(lines):
        return None
    line = lines[row]
    matches = list(WIKILINK_RE.finditer(line))
    if not matches:
        return None

    # Exact span hit first
    for m in matches:
        if m.start() <= col <= m.end():
            return m.group(1).strip()

    # Fallback: closest wikilink on the same line
    closest = min(matches, key=lambda m: min(abs(col - m.start()), abs(col - m.end())))
    return closest.group(1).strip()


def _matches_note_target(note: Note, raw_target: str) -> bool:
    q = raw_target.strip().lower()
    if not q:
        return False
    if note.title.strip().lower() == q:
        return True
    if note.path.stem.lower() == q or note.path.name.lower() == q:
        return True
    q_slug = slugify(raw_target)
    if q_slug and note.path.stem.lower().endswith(f"-{q_slug}"):
        return True
    return False


def resolve_wikilink(
    workspace: Workspace,
    target: str,
    notes: list[Note] | None = None,
) -> Note | None:
    """Resolve a [[Target]] string to a Note in the workspace."""
    q = target.strip().lower()
    if not q:
        return None
    pool = notes if notes is not None else workspace.iter_notes()

    # 1. Exact title / filename / slug match
    for note in pool:
        if _matches_note_target(note, target):
            return note

    # 2. Substring fallback on title (preferring most recently modified)
    for note in sorted(pool, key=lambda n: n.mtime, reverse=True):
        if q in note.title.lower():
            return note
    return None


def find_outgoing_links(
    workspace: Workspace,
    note: Note,
    notes: list[Note] | None = None,
) -> list[WikiLink]:
    """Return outgoing [[WikiLinks]] in note.body plus resolved schema `link` YAML fields."""
    pool = notes if notes is not None else workspace.iter_notes()
    results: list[WikiLink] = []
    seen_targets: set[tuple[str, str]] = set()

    for wl in extract_wikilinks(note.body):
        key = ("wikilink", wl.target.lower())
        if key in seen_targets:
            continue
        seen_targets.add(key)
        wl.resolved_note = resolve_wikilink(workspace, wl.target, notes=pool)
        results.append(wl)

    schema = resolve_schema_for_note(workspace, note)
    for spec in schema.fields:
        if spec.widget != "link":
            continue
        val = note.meta.get(spec.name)
        if not isinstance(val, str) or not val.strip():
            continue
        target_str = val.strip()
        key = (f"yaml:{spec.name}", target_str.lower())
        if key in seen_targets:
            continue
        seen_targets.add(key)
        resolved = resolve_wikilink(workspace, target_str, notes=pool)
        results.append(
            WikiLink(
                target=target_str,
                alias=None,
                line_no=0,
                snippet=f"{spec.name}: {target_str}",
                via=f"yaml:{spec.name}",
                resolved_note=resolved,
            )
        )
    return results


def _yaml_value_mentions_target(val: Any, target_note: Note) -> bool:
    target_title = target_note.title.strip().lower()
    if not target_title:
        return False
    if isinstance(val, str):
        return val.strip().lower() == target_title
    if isinstance(val, list):
        return any(isinstance(item, str) and item.strip().lower() == target_title for item in val)
    return False


def find_backlinks(
    workspace: Workspace,
    target_note: Note,
    notes: list[Note] | None = None,
) -> list[Backlink]:
    """Find every note in the workspace referencing target_note via [[WikiLink]] or YAML fields."""
    pool = notes if notes is not None else workspace.iter_notes()
    target_resolved = target_note.path.resolve()
    found: list[Backlink] = []
    seen: set[tuple[Path, str]] = set()

    for other in pool:
        if other.evicted:
            continue
        other_resolved = other.path.resolve()
        if other_resolved == target_resolved:
            continue

        # 1. Body [[WikiLink]] references
        for wl in extract_wikilinks(other.body):
            if _matches_note_target(target_note, wl.target):
                sig = (other_resolved, "wikilink")
                if sig not in seen:
                    seen.add(sig)
                    found.append(
                        Backlink(
                            source_note=other,
                            via="wikilink",
                            snippet=wl.snippet,
                        )
                    )
                break

        # 2. YAML frontmatter field references (e.g. pov: Don Quixote, rider: Don Quixote)
        for key, val in other.meta.items():
            k = str(key)
            if k.lower() in BACKLINK_SKIP_YAML_KEYS:
                continue
            if _yaml_value_mentions_target(val, target_note):
                via = f"yaml:{k}"
                sig = (other_resolved, via)
                if sig not in seen:
                    seen.add(sig)
                    found.append(
                        Backlink(
                            source_note=other,
                            via=via,
                            snippet=f"{k}: {val}",
                        )
                    )

    found.sort(key=lambda b: (b.source_note.title.lower(), b.via))
    return found


def count_backlinks(workspace: Workspace, target_note: Note) -> int:
    """Return the total number of incoming backlinks to target_note."""
    return len(find_backlinks(workspace, target_note))
