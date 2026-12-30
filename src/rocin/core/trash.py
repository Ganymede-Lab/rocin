"""Manifest-backed Trash, 1-key Recovery, and opt-in retention policy for Rocin workspaces."""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from rocin.core.config import load_config
from rocin.core.frontmatter import extract_title, parse_document, safe_load_yaml
from rocin.core.icloud import (
    exists_or_evicted,
    icloud_placeholder_for,
    is_dataless_file,
    is_icloud_evicted,
    materialize_icloud_file,
)
from rocin.core.io_utils import atomic_write_text, ensure_no_symlink_components, file_lock, slugify
from rocin.core.templates import DIR_TO_KIND, RESERVED_NON_NOTE_DIRS

if TYPE_CHECKING:
    from rocin.core.workspace import Workspace


@dataclass
class TrashedNote:
    trashed_name: str
    path: Path
    original_rel_path: str
    title: str
    kind: str
    trashed_at: str
    size_bytes: int
    in_draft_binder: bool = False
    evicted: bool = False

    @property
    def age_days(self) -> float:
        try:
            dt = datetime.fromisoformat(self.trashed_at)
            return max(0.0, (datetime.now() - dt).total_seconds() / 86400.0)
        except ValueError:
            return 0.0


def load_trash_manifest(ws: Workspace) -> dict[str, dict[str, Any]]:
    try:
        ensure_no_symlink_components(ws.trash_dir, ws.base_dir, allow_root=False)
    except ValueError:
        return {}
    manifest_path = ws.trash_manifest_path
    if manifest_path.is_symlink():
        return {}
    if is_icloud_evicted(manifest_path) and not materialize_icloud_file(manifest_path, timeout=2.0):
        return {}
    if not manifest_path.exists():
        return {}
    try:
        loaded = safe_load_yaml(manifest_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, yaml.YAMLError, ValueError, TypeError, RecursionError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    items = loaded.get("items")
    if not isinstance(items, dict):
        return {}
    return {str(k): v for k, v in items.items() if isinstance(v, dict)}


def save_trash_manifest(ws: Workspace, items: dict[str, dict[str, Any]]) -> None:
    ensure_no_symlink_components(ws.trash_dir, ws.base_dir, allow_root=False)
    manifest_path = ws.trash_manifest_path
    if not items:
        if manifest_path.exists() and not manifest_path.is_symlink():
            manifest_path.unlink(missing_ok=True)
        return
    ws.trash_dir.mkdir(parents=True, exist_ok=True)
    dumped = yaml.safe_dump({"items": items}, sort_keys=False, allow_unicode=True)
    atomic_write_text(manifest_path, dumped)


def resolve_trash_file(ws: Workspace, trashed_name: str) -> Path:
    clean = trashed_name.strip()
    if not clean or "/" in clean or "\\" in clean or clean in {".", ".."} or "\x00" in clean:
        raise ValueError(f"Invalid trashed filename: '{trashed_name}'")
    ensure_no_symlink_components(ws.trash_dir, ws.base_dir, allow_root=False)
    candidate = ws.trash_dir / clean
    ensure_no_symlink_components(candidate, ws.trash_dir, allow_root=False)
    return candidate


def is_safe_restore_rel_path(orig_rel: str) -> bool:
    if not orig_rel or "\x00" in orig_rel:
        return False
    candidate = Path(orig_rel)
    if candidate.is_absolute() or ".." in candidate.parts or len(candidate.parts) < 2:
        return False
    if candidate.parts[0].lower() in RESERVED_NON_NOTE_DIRS:
        return False
    if any(part.startswith(".") for part in candidate.parts[:-1]):
        return False
    leaf = candidate.name
    lower_leaf = leaf.lower()
    if lower_leaf.endswith(".md") and not leaf.startswith("."):
        return True
    if leaf.startswith(".") and lower_leaf.endswith(".md.icloud") and len(leaf) > len("..md.icloud"):
        return True
    return False


def trash_note(ws: Workspace, path: Path, in_draft_binder: bool = False) -> Path:
    """Safely archive a note into .trash/ with manifest metadata for 1-key recovery."""
    resolved = ws.ensure_inside_workspace(path, allow_global_templates=False)
    if resolved == ws.scratchpad.resolve():
        raise ValueError("Scratchpad cannot be trashed.")
    ensure_no_symlink_components(ws.trash_dir, ws.base_dir, allow_root=False)
    ws.trash_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    trashed_at = datetime.now().isoformat(timespec="seconds")

    dataless = is_dataless_file(resolved)
    stub = icloud_placeholder_for(resolved)
    if dataless and resolved.exists():
        src = resolved
        evicted = True
        is_stub = False
    elif not resolved.exists() and stub.exists():
        src = stub
        evicted = True
        is_stub = True
    else:
        src = resolved
        evicted = False
        is_stub = False
    if not src.exists():
        raise FileNotFoundError(f"File not found: {resolved}")

    try:
        rel_path = resolved.relative_to(ws.base_dir.resolve()).as_posix()
    except ValueError:
        rel_path = resolved.name
    top = Path(rel_path).parts[0] if len(Path(rel_path).parts) > 1 else "draft"
    kind = DIR_TO_KIND.get(top, top)
    title = resolved.stem
    size_bytes = 0
    try:
        size_bytes = src.stat().st_size
    except OSError:
        size_bytes = 0
    if not evicted:
        try:
            note = ws.load_note(resolved)
            title = note.title
            kind = note.kind
        except (OSError, ValueError):
            pass

    with file_lock(ws.trash_manifest_path):
        dest = ws.trash_dir / f"{stamp}-{src.name}"
        counter = 2
        while dest.exists():
            dest = ws.trash_dir / f"{stamp}-{counter}-{src.name}"
            counter += 1
        os.replace(src, dest)
        ws.invalidate_cache(resolved)

        manifest = load_trash_manifest(ws)
        manifest[dest.name] = {
            "original_rel_path": rel_path,
            "title": title,
            "kind": kind,
            "trashed_at": trashed_at,
            "size_bytes": size_bytes,
            "in_draft_binder": bool(in_draft_binder or top == "draft"),
            "is_icloud_stub": is_stub,
        }
        save_trash_manifest(ws, manifest)
    return dest


def list_trash(ws: Workspace) -> list[TrashedNote]:
    """List all archived notes in .trash/ (newest first), including legacy files."""
    if not ws.trash_dir.exists() or ws.trash_dir.is_symlink():
        return []
    manifest = load_trash_manifest(ws)
    entries: list[TrashedNote] = []

    for item in sorted(ws.trash_dir.iterdir()):
        if item.is_symlink() or not item.is_file():
            continue
        if item.name == "manifest.yaml":
            continue
        evicted = False
        if item.name.endswith(".icloud"):
            evicted = True
        elif item.suffix.lower() != ".md":
            continue
        elif is_icloud_evicted(item):
            evicted = True
        meta = manifest.get(item.name, {})
        orig_rel = str(meta.get("original_rel_path") or "").strip()
        if not orig_rel:
            inferred_name = re.sub(r"^\d{8}-\d{6}(?:-\d+)?-", "", item.name)
            if inferred_name.endswith(".icloud"):
                inferred_name = inferred_name[: -len(".icloud")].lstrip(".")
            orig_rel = f"draft/{inferred_name}"
        title = str(meta.get("title") or "").strip()
        kind = str(meta.get("kind") or "").strip() or "note"
        if not title:
            if not evicted:
                try:
                    raw = item.read_text(encoding="utf-8", errors="replace")
                    fm, body, _ = parse_document(raw)
                    title = extract_title(fm, body, item.stem)
                    if isinstance(fm.get("type"), str) and fm["type"].strip():
                        kind = fm["type"].strip().lower()
                except OSError:
                    title = item.stem
            else:
                title = item.stem
        trashed_at = str(meta.get("trashed_at") or "").strip()
        try:
            st = item.stat()
            size_bytes = int(meta.get("size_bytes") or st.st_size)
            if not trashed_at:
                trashed_at = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
        except OSError:
            size_bytes = int(meta.get("size_bytes") or 0)
        entries.append(
            TrashedNote(
                trashed_name=item.name,
                path=item,
                original_rel_path=orig_rel,
                title=title,
                kind=kind,
                trashed_at=trashed_at,
                size_bytes=size_bytes,
                in_draft_binder=bool(meta.get("in_draft_binder", orig_rel.startswith("draft/"))),
                evicted=evicted,
            )
        )

    entries.sort(key=lambda e: e.trashed_at, reverse=True)
    return entries


def restore_trashed_note(ws: Workspace, trashed_name: str, binder: Any = None) -> Path:
    """Restore a trashed note back to its original folder (and Binder if Draft)."""
    with file_lock(ws.trash_manifest_path):
        src = resolve_trash_file(ws, trashed_name)
        if not src.exists():
            raise FileNotFoundError(f"Trashed note not found: {trashed_name}")
        manifest = load_trash_manifest(ws)
        info = manifest.get(src.name, {})

        is_stub = bool(info.get("is_icloud_stub")) or src.name.endswith(".icloud")
        orig_rel = str(info.get("original_rel_path") or "").strip()
        if not orig_rel:
            inferred = re.sub(r"^\d{8}-\d{6}(?:-\d+)?-", "", src.name)
            if inferred.endswith(".icloud"):
                inferred = inferred[: -len(".icloud")].lstrip(".")
            orig_rel = f"draft/{inferred}"

        if is_safe_restore_rel_path(orig_rel):
            rel_candidate = Path(orig_rel)
        else:
            raw_stem = Path(orig_rel).stem or src.stem
            safe_stem = slugify(raw_stem) if raw_stem else "restored-note"
            rel_candidate = Path("draft") / f"{safe_stem}.md"

        target = ws.base_dir / rel_candidate
        ensure_no_symlink_components(target, ws.base_dir, allow_root=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        if exists_or_evicted(target):
            target = ws.unique_target_path(target.parent, target.stem)
            ensure_no_symlink_components(target, ws.base_dir, allow_root=False)

        dest_path = icloud_placeholder_for(target) if is_stub else target
        if is_stub:
            ensure_no_symlink_components(dest_path, ws.base_dir, allow_root=False)

        os.replace(src, dest_path)
        try:
            mode = stat.S_IMODE(dest_path.stat().st_mode)
            if mode & 0o111:
                os.chmod(dest_path, mode & ~0o111)
        except OSError:
            pass
        manifest.pop(src.name, None)
        save_trash_manifest(ws, manifest)
        ws.invalidate_cache(target)

    in_draft = bool(info.get("in_draft_binder", False)) or (
        target.parent.resolve() == ws.draft_dir.resolve()
    )
    if in_draft and binder is not None:
        note_title = str(info.get("title") or target.stem)
        binder.add_file(target, title=note_title)
    return target


def delete_trashed_note(ws: Workspace, trashed_name: str) -> None:
    """Permanently delete a single archived note strictly inside .trash/."""
    with file_lock(ws.trash_manifest_path):
        target = resolve_trash_file(ws, trashed_name)
        if not target.exists():
            raise FileNotFoundError(f"Trashed note not found: {trashed_name}")
        target.unlink()
        manifest = load_trash_manifest(ws)
        if target.name in manifest:
            manifest.pop(target.name, None)
            save_trash_manifest(ws, manifest)


def empty_trash(ws: Workspace, older_than_days: int | None = None) -> tuple[int, int]:
    """Permanently delete archived notes in .trash/ (all or older than N days)."""
    items = list_trash(ws)
    if not items:
        return 0, 0
    manifest = load_trash_manifest(ws)
    removed = 0
    freed_bytes = 0
    for item in items:
        if older_than_days is not None and item.age_days < float(older_than_days):
            continue
        target = resolve_trash_file(ws, item.trashed_name)
        if target.exists():
            target.unlink()
            removed += 1
            freed_bytes += item.size_bytes
        manifest.pop(item.trashed_name, None)
    save_trash_manifest(ws, manifest)
    return removed, freed_bytes


def trash_summary(ws: Workspace) -> tuple[int, int, int]:
    """Return (total_count, total_bytes, count_older_than_30_days) for .trash/."""
    items = list_trash(ws)
    total_bytes = sum(i.size_bytes for i in items)
    old_count = sum(1 for i in items if i.age_days >= 30.0)
    return len(items), total_bytes, old_count


def apply_trash_retention(ws: Workspace, retention_days: int | None = None) -> tuple[int, int]:
    """Apply opt-in trash_retention_days policy (0 or None = manual, never deletes)."""
    days = retention_days
    if days is None:
        cfg = load_config(ws.root_dir)
        try:
            days = int(cfg.get("trash_retention_days") or 0)
        except (ValueError, TypeError):
            days = 0
    if days <= 0:
        return 0, 0
    return empty_trash(ws, older_than_days=days)
