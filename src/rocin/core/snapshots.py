"""Plain-file iCloud-safe scene snapshots, diffing, and non-destructive restore."""

from __future__ import annotations

import difflib
import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from rocin.core.io_utils import atomic_create_unique_text
from rocin.core.workspace import (
    Workspace,
    atomic_write_text,
    ensure_no_symlink_components,
    slugify,
)


@dataclass
class Snapshot:
    path: Path
    scene_key: str
    timestamp: str
    label: str
    size: int

    @property
    def display_name(self) -> str:
        if self.label:
            return f"{self.timestamp}  {self.label}"
        return self.timestamp


def _scene_snapshot_dir(workspace: Workspace, note_path: Path) -> tuple[str, Path]:
    ensure_no_symlink_components(workspace.snapshots_dir, workspace.base_dir, allow_root=False)
    rel = note_path.resolve().relative_to(workspace.base_dir.resolve()).as_posix()
    raw_key = rel.removesuffix(".md").replace("/", "__")
    base_slug = slugify(raw_key)
    # Disambiguate long nested paths so 80-char slug truncation never collides across notes.
    if len(raw_key) > 64:
        digest = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:12]
        key = f"{base_slug[:64]}-{digest}"
    else:
        key = base_slug
    snap_dir = workspace.snapshots_dir / key
    ensure_no_symlink_components(snap_dir, workspace.snapshots_dir, allow_root=False)
    return key, snap_dir


def create_snapshot(workspace: Workspace, note_path: Path, label: str = "") -> Snapshot:
    resolved = workspace.ensure_inside_workspace(note_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Cannot snapshot missing file: {resolved}")

    scene_key, snap_dir = _scene_snapshot_dir(workspace, resolved)
    snap_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.now()
    ts = now.strftime("%Y%m%d-%H%M%S")
    clean_label = slugify(label) if label.strip() else ""
    stem = f"{ts}-{clean_label}" if clean_label else ts

    content = resolved.read_text(encoding="utf-8", errors="replace")
    candidate = atomic_create_unique_text(snap_dir, stem, ".md", content)

    return Snapshot(
        path=candidate,
        scene_key=scene_key,
        timestamp=ts,
        label=clean_label,
        size=candidate.stat().st_size,
    )


def list_snapshots(workspace: Workspace, note_path: Path) -> list[Snapshot]:
    resolved = workspace.ensure_inside_workspace(note_path)
    scene_key, snap_dir = _scene_snapshot_dir(workspace, resolved)
    if not snap_dir.exists():
        return []

    snapshots: list[Snapshot] = []
    for path in sorted(snap_dir.glob("*.md"), reverse=True):
        if path.is_symlink() or not path.is_file():
            continue
        stem = path.stem
        parts = stem.split("-", 2)
        if len(parts) >= 2 and len(parts[0]) == 8 and len(parts[1]) == 6:
            ts = f"{parts[0]}-{parts[1]}"
            label = parts[2] if len(parts) == 3 else ""
        else:
            ts = stem
            label = ""
        try:
            size = path.stat().st_size
        except OSError:
            continue
        snapshots.append(
            Snapshot(
                path=path,
                scene_key=scene_key,
                timestamp=ts,
                label=label,
                size=size,
            )
        )
    return snapshots


def _ensure_snapshot_inside(workspace: Workspace, snapshot: Snapshot) -> Path:
    ensure_no_symlink_components(workspace.snapshots_dir, workspace.base_dir, allow_root=False)
    return ensure_no_symlink_components(snapshot.path, workspace.snapshots_dir, allow_root=False)


def diff_snapshot(snapshot: Snapshot, current_path: Path, workspace: Workspace | None = None) -> str:
    if (
        snapshot.path.is_symlink()
        or snapshot.path.parent.is_symlink()
        or snapshot.path.parent.parent.is_symlink()
        or current_path.is_symlink()
    ):
        raise ValueError("Refusing to diff symlinked file or directory.")
    if workspace is not None:
        _ensure_snapshot_inside(workspace, snapshot)
        workspace.ensure_inside_workspace(current_path, allow_global_templates=False)
    snap_lines = snapshot.path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    curr_lines = current_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    diff = difflib.unified_diff(
        snap_lines,
        curr_lines,
        fromfile=f"snapshot/{snapshot.path.name}",
        tofile=f"current/{current_path.name}",
        lineterm="\n",
    )
    return "".join(diff)


def restore_snapshot(workspace: Workspace, snapshot: Snapshot, target_path: Path) -> Snapshot:
    """Restore a snapshot safely by auto-snapshotting the current draft first."""
    resolved = workspace.ensure_inside_workspace(target_path, allow_global_templates=False)
    snap_resolved = _ensure_snapshot_inside(workspace, snapshot)
    snap_content = snap_resolved.read_text(encoding="utf-8", errors="replace")
    backup = create_snapshot(workspace, resolved, label="pre-restore")
    atomic_write_text(resolved, snap_content)
    workspace.invalidate_cache(resolved)
    return backup
