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


def fetch_sha256(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as resp:
        return hashlib.sha256(resp.read()).hexdigest()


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

    version = args.version.lstrip("v")
    tarball_url = f"https://github.com/{args.repo}/archive/refs/tags/v{version}.tar.gz"
    print(f"Downloading {tarball_url} ...")
    sha256 = fetch_sha256(tarball_url)
    print(f"SHA256: {sha256}")

    formula_path = Path(args.formula).expanduser()
    text = formula_path.read_text(encoding="utf-8")

    new_text, n_url = re.subn(
        r'(^\s*url\s+")https://github\.com/[^"]+/archive/refs/tags/v[^"]+\.tar\.gz(")',
        rf'\g<1>{tarball_url}\g<2>',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    new_text, n_sha = re.subn(
        r'(^\s*sha256\s+")[0-9a-f]{64}(")',
        rf'\g<1>{sha256}\g<2>',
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
