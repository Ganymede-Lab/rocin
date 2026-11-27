# Rocin

**Rocin** (*rocín* — workhorse) is a minimal, keyboard-first terminal word processor inspired by **WordStar 4.0** and **Scrivener's Binder**, paired with **`scribe`** as its fast CLI capture and query tool.

All writing lives as plain-text Markdown with extensible YAML frontmatter in iCloud Drive (`~/Library/Mobile Documents/com~apple~CloudDocs/Scribe/` by default, overridable via `ROCIN_DIR` or `SCRIBE_DIR`).

## Commands

- `rocin [project]` — Launch the fullscreen TUI word processor
- `scribe ...` — Fast CLI for creating, opening, listing, searching, snapshotting, and compiling notes

## Installation

```bash
pipx install -e ~/rocin
```
