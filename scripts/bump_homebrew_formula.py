#!/usr/bin/env python3
"""Helper script to bump Formula/rocin.rb to a new tagged release version.

Usage:
    python3 scripts/bump_homebrew_formula.py --version 0.6.0 --formula ~/homebrew-tap/Formula/rocin.rb
"""

from __future__ import annotations

import argparse
import hashlib
import re
import urllib.request
from pathlib import Path


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-.][0-9A-Za-z.]+)?$")


def fetch_sha256(url: str) -> str:
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS tarball URL: {url}")
    with urllib.request.urlopen(url, timeout=30) as resp:
        final_url = resp.geturl()
        if not final_url.startswith("https://"):
            raise ValueError(f"Refusing redirect to non-HTTPS URL: {final_url}")
        return hashlib.file_digest(resp, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Update Formula/rocin.rb for a new GitHub release tag.")
    parser.add_argument("--version", required=True, help="Release version without leading v (e.g. 0.6.0)")
    parser.add_argument(
        "--formula",
        default=str(Path.home() / "homebrew-tap" / "Formula" / "rocin.rb"),
        help="Path to Formula/rocin.rb",
    )
    parser.add_argument("--repo", default="Ganymede-Lab/rocin", help="GitHub owner/repo")
    args = parser.parse_args()

    version = args.version.lstrip("v").strip()
    if not _VERSION_RE.match(version):
        raise ValueError(f"Invalid release version: {args.version!r}")
    repo = args.repo.strip()
    if not _REPO_RE.match(repo):
        raise ValueError(f"Invalid GitHub owner/repo: {args.repo!r}")

    tarball_url = f"https://github.com/{repo}/archive/refs/tags/v{version}.tar.gz"
    print(f"Downloading {tarball_url} ...")
    sha256 = fetch_sha256(tarball_url)
    print(f"SHA256: {sha256}")

    formula_path = Path(args.formula).expanduser()
    if formula_path.is_symlink():
        raise ValueError(f"Refusing to modify symlinked formula: {formula_path}")
    text = formula_path.read_text(encoding="utf-8")

    new_text, n_url = re.subn(
        r'(^\s*url\s+")https://github\.com/[^"]+/archive/refs/tags/v[^"]+\.tar\.gz(")',
        lambda m: f"{m.group(1)}{tarball_url}{m.group(2)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    new_text, n_sha = re.subn(
        r'(^\s*sha256\s+")[0-9a-f]{64}(")',
        lambda m: f"{m.group(1)}{sha256}{m.group(2)}",
        new_text,
        count=1,
        flags=re.MULTILINE,
    )
    if n_url != 1 or n_sha != 1:
        raise RuntimeError(f"Expected 1 url and 1 top-level sha256 replacement, got url={n_url}, sha={n_sha}")

    formula_path.write_text(new_text, encoding="utf-8")
    print(f"Updated {formula_path} to v{version}.")


if __name__ == "__main__":
    main()
