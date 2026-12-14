"""Helpers for handling macOS iCloud Drive evicted (.icloud & SF_DATALESS) files safely."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

# macOS FileProvider marks offloaded iCloud Drive files with SF_DATALESS (0x40000000).
# Reading a dataless file while offline blocks the kernel and raises TimeoutError (Errno 60).
SF_DATALESS: int = getattr(stat, "SF_DATALESS", 0x40000000)
ICLOUD_DOCS_ROOT: Path = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"


def _is_under_icloud_drive(path: Path) -> bool:
    try:
        resolved = path.expanduser().resolve()
        icloud_root = ICLOUD_DOCS_ROOT.expanduser().resolve()
    except OSError:
        return False
    return resolved == icloud_root or icloud_root in resolved.parents


def is_dataless_file(path: Path) -> bool:
    """Return True if path is a macOS FileProvider dataless (evicted) file via non-materializing lstat."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    flags = getattr(st, "st_flags", 0)
    return bool(flags & SF_DATALESS)


def icloud_placeholder_for(path: Path) -> Path:
    """Return the macOS iCloud stub path for a given file (e.g. foo.md -> .foo.md.icloud)."""
    return path.with_name(f".{path.name}.icloud")


def is_icloud_placeholder(path: Path) -> bool:
    """Return True if path itself is a macOS .*.icloud evicted stub."""
    name = path.name
    return name.startswith(".") and name.endswith(".icloud") and len(name) > len("..icloud")


def path_from_icloud_placeholder(placeholder: Path) -> Path | None:
    """Convert .foo.md.icloud back to its logical sibling path foo.md."""
    if not is_icloud_placeholder(placeholder):
        return None
    logical_name = placeholder.name[1 : -len(".icloud")]
    if not logical_name:
        return None
    return placeholder.with_name(logical_name)


def is_icloud_evicted(path: Path) -> bool:
    """Return True if path is currently evicted to iCloud (SF_DATALESS or .icloud stub)."""
    if is_dataless_file(path):
        return True
    return not path.exists() and icloud_placeholder_for(path).exists()


def exists_or_evicted(path: Path) -> bool:
    """Return True if path exists locally OR is present as an evicted .icloud/dataless file."""
    return path.exists() or icloud_placeholder_for(path).exists()


def find_evicted_markdown(directory: Path, recursive: bool = True) -> list[Path]:
    """Return logical .md Paths for evicted .*.md.icloud stubs inside directory."""
    if not directory.exists():
        return []
    iterator = directory.rglob(".*.md.icloud") if recursive else directory.glob(".*.md.icloud")
    found: list[Path] = []
    for stub in sorted(iterator):
        if stub.is_symlink() or not stub.is_file():
            continue
        # Ignore stubs inside hidden subdirectories (like .snapshots/)
        rel_parts = stub.relative_to(directory).parts
        if any(part.startswith(".") for part in rel_parts[:-1]):
            continue
        logical = path_from_icloud_placeholder(stub)
        if logical is not None and not logical.exists():
            found.append(logical)
    return found


def materialize_icloud_file(path: Path, timeout: float = 4.0) -> bool:
    """Trigger macOS `brctl download` for an evicted (.icloud or SF_DATALESS) file and wait briefly."""
    dataless = is_dataless_file(path)
    if path.exists() and not dataless:
        return True

    if dataless:
        if path.is_symlink():
            return False
        target = path
    else:
        stub = icloud_placeholder_for(path)
        if stub.is_symlink() or not stub.exists():
            return False
        # Do not stall calling brctl on committed fake .icloud files outside iCloud Drive
        if not _is_under_icloud_drive(stub):
            return False
        target = stub

    brctl = shutil.which("brctl")
    if not brctl:
        return False
    try:
        subprocess.run(
            [brctl, "download", str(target.resolve())],
            capture_output=True,
            check=False,
            timeout=3.0,
        )
    except (OSError, subprocess.SubprocessError):
        return False

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and not is_dataless_file(path):
            return True
        time.sleep(0.1)
    return path.exists() and not is_dataless_file(path)
