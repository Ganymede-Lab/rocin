"""Scribe CLI: fast terminal capture, query, template, snapshot, stats, and compile tool for Rocin."""

from __future__ import annotations

import sys

from rocin.cli.parser import (
    _collect_long_flags,
    _reorder_new_subcommand_args,
    build_parser,
    normalize_argv,
)


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    known_long_flags = _collect_long_flags(parser)
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(
        _reorder_new_subcommand_args(normalize_argv(raw_argv, known_long_flags))
    )
    try:
        args.func(args)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


__all__ = ["build_parser", "main", "normalize_argv"]

if __name__ == "__main__":
    main()
