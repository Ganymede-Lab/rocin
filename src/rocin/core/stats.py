"""Manuscript & workspace statistics (chapter, status, POV, and kind breakdowns)."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from rocin.core.binder import Binder, BinderNode
from rocin.core.frontmatter import sanitize_terminal_text
from rocin.core.schemas import _safe_int
from rocin.core.workspace import Note, Workspace


@dataclass
class ManuscriptStats:
    project: str
    total_draft_words: int
    total_word_goal: int
    draft_scenes: int
    total_notes: int
    by_chapter: list[tuple[str, int, int, int]]  # (title, scenes, words, goal)
    by_status: list[tuple[str, int, int]]  # (status, scenes, words)
    by_pov: list[tuple[str, int, int]]  # (pov, scenes, words)
    by_kind: list[tuple[str, int, int]]  # (kind, count, words)


def _progress_bar(current: int, goal: int, width: int = 10) -> str:
    if goal <= 0:
        return ""
    pct = min(100, int((current / goal) * 100))
    filled = round((pct / 100) * width)
    bar = "█" * filled + "░" * (width - filled)
    return f"[{bar}] {pct:3d}% ({current:,}/{goal:,}w)"


def compute_workspace_stats(
    workspace: Workspace, binder: Binder | None = None
) -> ManuscriptStats:
    """Compute Draft manuscript stats by chapter, status, and POV plus full workspace kind counts."""
    b = binder if binder is not None else Binder(workspace)
    status_acc: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    pov_acc: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_chapter: list[tuple[str, int, int, int]] = []
    total_draft_words = 0
    total_word_goal = 0
    draft_scenes = 0

    def _load_scene_metrics(rel_path: str) -> tuple[int, int, str, str] | None:
        full = b._resolve_safe_node_path(rel_path)
        if full is None or not full.exists() or not full.is_file():
            return None
        note = workspace.load_note(full)
        if note.evicted:
            return None
        words = note.word_count
        goal = max(0, _safe_int(note.meta.get("word_goal"), 0))
        raw_status = str(note.meta.get("status") or "(unset)").strip() or "(unset)"
        raw_pov = str(note.meta.get("pov") or "(unset)").strip() or "(unset)"
        return words, goal, raw_status, raw_pov

    def _collect_folder(node: BinderNode) -> tuple[int, int, int]:
        nonlocal total_draft_words, total_word_goal, draft_scenes
        scenes = 0
        words = 0
        goal = 0
        for child in node.children:
            if child.node_type == "folder":
                c_s, c_w, c_g = _collect_folder(child)
                scenes += c_s
                words += c_w
                goal += c_g
            elif child.path:
                m = _load_scene_metrics(child.path)
                if m is None:
                    continue
                w, g, st, pv = m
                scenes += 1
                words += w
                goal += g
                draft_scenes += 1
                total_draft_words += w
                total_word_goal += g
                status_acc[st][0] += 1
                status_acc[st][1] += w
                pov_acc[pv][0] += 1
                pov_acc[pv][1] += w
        return scenes, words, goal

    loose_scenes = 0
    loose_words = 0
    loose_goal = 0
    for top in b.draft:
        if top.node_type == "folder":
            c_s, c_w, c_g = _collect_folder(top)
            by_chapter.append((top.title, c_s, c_w, c_g))
        elif top.path:
            m = _load_scene_metrics(top.path)
            if m is None:
                continue
            w, g, st, pv = m
            loose_scenes += 1
            loose_words += w
            loose_goal += g
            draft_scenes += 1
            total_draft_words += w
            total_word_goal += g
            status_acc[st][0] += 1
            status_acc[st][1] += w
            pov_acc[pv][0] += 1
            pov_acc[pv][1] += w

    if loose_scenes > 0:
        label = "(Top-level Draft)" if by_chapter else "Draft"
        by_chapter.insert(0, (label, loose_scenes, loose_words, loose_goal))

    # Full workspace breakdown by kind
    all_notes: list[Note] = workspace.iter_notes()
    kind_acc: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for n in all_notes:
        kind_acc[n.kind][0] += 1
        kind_acc[n.kind][1] += n.word_count

    by_status = sorted(
        [(k, v[0], v[1]) for k, v in status_acc.items()],
        key=lambda row: (-row[2], row[0].lower()),
    )
    by_pov = sorted(
        [(k, v[0], v[1]) for k, v in pov_acc.items()],
        key=lambda row: (-row[2], row[0].lower()),
    )
    by_kind = sorted(
        [(k, v[0], v[1]) for k, v in kind_acc.items()],
        key=lambda row: (-row[2], row[0].lower()),
    )

    return ManuscriptStats(
        project=workspace.name,
        total_draft_words=total_draft_words,
        total_word_goal=total_word_goal,
        draft_scenes=draft_scenes,
        total_notes=len(all_notes),
        by_chapter=by_chapter,
        by_status=by_status,
        by_pov=by_pov,
        by_kind=by_kind,
    )


def format_stats_text(stats: ManuscriptStats) -> str:
    """Format ManuscriptStats as a crisp, ANSI-safe terminal report."""
    lines: list[str] = []
    title = sanitize_terminal_text(stats.project)
    lines.append(f"Rocin Manuscript Stats — {title}")
    lines.append("─" * max(36, len(lines[0])))
    goal_bit = f"  {_progress_bar(stats.total_draft_words, stats.total_word_goal)}" if stats.total_word_goal > 0 else ""
    lines.append(
        f"Draft Total:  {stats.total_draft_words:,} words across {stats.draft_scenes} scene(s)"
        f"  ({stats.total_notes} total workspace notes){goal_bit}"
    )

    if stats.by_chapter:
        lines.append("")
        lines.append("By Chapter:")
        width = max(16, max(len(sanitize_terminal_text(c[0])) for c in stats.by_chapter))
        for chap, scenes, words, goal in stats.by_chapter:
            clean = sanitize_terminal_text(chap)
            bar = f"  {_progress_bar(words, goal)}" if goal > 0 else ""
            lines.append(f"  {clean:{width}}  {scenes:3d} scenes  {words:7,}w{bar}")

    if stats.by_status:
        lines.append("")
        lines.append("By Status:")
        width = max(12, max(len(sanitize_terminal_text(s[0])) for s in stats.by_status))
        for status, scenes, words in stats.by_status:
            clean = sanitize_terminal_text(status)
            pct = int((words / stats.total_draft_words) * 100) if stats.total_draft_words > 0 else 0
            lines.append(f"  {clean:{width}}  {scenes:3d} scenes  {words:7,}w  ({pct:3d}%)")

    if stats.by_pov:
        lines.append("")
        lines.append("By POV:")
        width = max(16, max(len(sanitize_terminal_text(p[0])) for p in stats.by_pov))
        for pov, scenes, words in stats.by_pov:
            clean = sanitize_terminal_text(pov)
            pct = int((words / stats.total_draft_words) * 100) if stats.total_draft_words > 0 else 0
            lines.append(f"  {clean:{width}}  {scenes:3d} scenes  {words:7,}w  ({pct:3d}%)")

    if stats.by_kind:
        lines.append("")
        lines.append("Workspace Notes by Type:")
        width = max(12, max(len(sanitize_terminal_text(k[0])) for k in stats.by_kind))
        for kind, cnt, words in stats.by_kind:
            clean = sanitize_terminal_text(kind)
            lines.append(f"  {clean:{width}}  {cnt:3d} notes   {words:7,}w")

    return "\n".join(lines)


def format_stats_json(stats: ManuscriptStats) -> str:
    payload: dict[str, Any] = {
        "project": stats.project,
        "total_draft_words": stats.total_draft_words,
        "total_word_goal": stats.total_word_goal,
        "draft_scenes": stats.draft_scenes,
        "total_notes": stats.total_notes,
        "by_chapter": [
            {"chapter": c, "scenes": s, "words": w, "word_goal": g}
            for c, s, w, g in stats.by_chapter
        ],
        "by_status": [
            {"status": st, "scenes": s, "words": w}
            for st, s, w in stats.by_status
        ],
        "by_pov": [
            {"pov": pv, "scenes": s, "words": w}
            for pv, s, w in stats.by_pov
        ],
        "by_kind": [
            {"kind": k, "count": cnt, "words": w}
            for k, cnt, w in stats.by_kind
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
