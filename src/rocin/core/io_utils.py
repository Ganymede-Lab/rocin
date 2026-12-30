"""Shared filesystem safety, atomic I/O, slug, word-count, and display path primitives."""

from __future__ import annotations

import hashlib
import math
import os
import re
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]


def ensure_no_symlink_components(
    path: Path, root: Path, *, allow_root: bool = False
) -> Path:
    """Verify path has no symlink components under root and strictly stays inside root."""
    if root.is_symlink():
        raise ValueError(f"Refusing symlinked workspace root: {root}")
    if path.is_symlink():
        raise ValueError(f"Refusing to access symlink: {path}")

    # Normalize relative paths and `.` / `..` WITHOUT dereferencing symlinks so the
    # component walk always runs even when `path` is relative or unnormalized.
    norm_path = Path(os.path.abspath(str(path)))
    norm_root = Path(os.path.abspath(str(root)))
    root_resolved = root.resolve()

    rel: Path | None = None
    walk_base = norm_root
    for base in (norm_root, root_resolved):
        try:
            rel = norm_path.relative_to(base)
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
    """Crash-safe atomic write inside the target directory, refusing symlinks and preserving mode."""
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path}")
    existing_mode: int | None = None
    try:
        st = path.lstat()
        if stat.S_ISREG(st.st_mode):
            existing_mode = stat.S_IMODE(st.st_mode)
    except OSError:
        existing_mode = None

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        target_mode = existing_mode if existing_mode is not None else 0o644
        try:
            os.chmod(tmp_path, target_mode)
        except OSError:
            pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


@contextmanager
def file_lock(target_path: Path) -> Iterator[None]:
    """Advisory cross-process file lock stored in system temp dir (zero repo/iCloud clutter)."""
    if fcntl is None:
        yield
        return
    try:
        key = hashlib.sha256(os.path.abspath(str(target_path)).encode("utf-8")).hexdigest()[:32]
        lock_dir = Path(tempfile.gettempdir()) / "rocin-locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path = lock_dir / f"{key}.lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        yield
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass


def atomic_create_unique_text(directory: Path, stem: str, suffix: str, content: str) -> Path:
    """Atomically create a uniquely named file with O_CREAT|O_EXCL so concurrent calls never overwrite."""
    directory.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    counter = 1
    while True:
        name = f"{stem}{suffix}" if counter == 1 else f"{stem}-{counter}{suffix}"
        candidate = directory / name
        try:
            fd = os.open(candidate, flags, 0o644)
        except FileExistsError:
            counter += 1
            continue
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            try:
                candidate.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return candidate


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return slug[:80] or "untitled"


def count_words(text: str) -> int:
    return len(re.findall(r"\b\w+(?:['’-]\w+)*\b", text))


def safe_int(value: Any, default: int = 0) -> int:
    """Parse finite integer-like values safely, rejecting bools and NaN/Inf."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        num = float(value)
        if not math.isfinite(num):
            return default
        return int(num)
    except (TypeError, ValueError, OverflowError):
        return default


def format_progress_bar(
    current: int,
    goal: int,
    *,
    width: int = 10,
    fallback: str = "",
) -> str:
    """Format a compact Unicode word-goal progress meter."""
    if goal <= 0:
        return fallback
    pct = min(100, int((current / goal) * 100))
    filled = round((pct / 100) * width)
    bar = "█" * filled + "░" * (width - filled)
    return f"[{bar}] {pct:3d}% ({current:,}/{goal:,}w)"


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
