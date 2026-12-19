"""Shared filesystem safety, atomic I/O, slug, word-count, and display path primitives."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path


def ensure_no_symlink_components(
    path: Path, root: Path, *, allow_root: bool = False
) -> Path:
    """Verify path has no symlink components under root and strictly stays inside root."""
    if root.is_symlink():
        raise ValueError(f"Refusing symlinked workspace root: {root}")
    if path.is_symlink():
        raise ValueError(f"Refusing to access symlink: {path}")

    root_resolved = root.resolve()
    rel: Path | None = None
    walk_base = root
    for base in (root, root_resolved):
        try:
            rel = path.relative_to(base)
            walk_base = base
            break
        except ValueError:
            continue

    if rel is not None:
        current = walk_base
        for part in rel.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"Refusing path through symlinked directory: {current}")

    resolved = path.resolve()
    if allow_root and resolved == root_resolved:
        return resolved
    if root_resolved not in resolved.parents:
        raise ValueError(f"Refusing to access path outside root ({root_resolved}): {resolved}")
    return resolved


def atomic_write_text(path: Path, content: str) -> None:
    """Crash-safe atomic write inside the target directory, refusing symlinks."""
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return slug[:80] or "untitled"


def count_words(text: str) -> int:
    return len(re.findall(r"\b\w+(?:['’-]\w+)*\b", text))


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f}KB"
    return f"{num_bytes / (1024 * 1024):.1f}MB"


def short_home_path(path: Path) -> str:
    """Compact path label replacing $HOME with ~."""
    text = str(path)
    home = str(Path.home())
    if text == home:
        return "~"
    if text.startswith(home + "/"):
        return "~" + text[len(home) :]
    return text


def friendly_display_path(path: Path) -> str:
    """Format a filesystem path clearly for macOS Finder / iCloud Drive users."""
    text = str(path)
    marker = "/Library/Mobile Documents/com~apple~CloudDocs/"
    if marker in text:
        return "iCloud Drive/" + text.split(marker, 1)[1]
    return short_home_path(path)
