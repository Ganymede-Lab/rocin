# Rocin Roadmap

Rocin is developed iteratively in plain-text-first milestones. All files remain portable Markdown + YAML across versions.

## Track A — Foundation, Recovery & Scale (`v0.6.0` — Shipped)
- [x] Built-in *Don Quixote* (`la-mancha`) demo project (`rocin --demo`, `scribe projects demo`)
- [x] `mtime_ns` + size in-memory note cache in `Workspace` for 500+ note libraries
- [x] Trash manifest, 1-key Restore (`Ctrl-K T`, Binder `Trash (N)`), incoming backlinks warning, opt-in `trash_retention_days`, and `scribe trash [list | restore | empty --older-than]`
- [x] Palette-driven CSS theme generator (`src/rocin/tui/themes.py`) and modular `src/rocin/tui/modals/` package
- [x] Internal `rocin.core.ledger` module alignment & auto-derived CLI long flags
- [x] GitHub Actions CI matrix (macOS + Linux, Python 3.11–3.14) + stress, corrupted YAML, and Unicode tests
- [x] Public `ROADMAP.md`, `SECURITY.md`, terminal/`tmux` compatibility table, and Homebrew tap bump script

## Track B — Novel & Revision Superpowers (`v0.7.0`)
- Live Markdown & Inline Ledger Preview right pane (`Ctrl-O M`): side-by-side rendered Markdown view of the active note that evaluates embedded ` ```ledger ` blocks inline as live formatted tables
- Project-wide Find & Replace (`Ctrl-Q A`) across prose and YAML frontmatter with preview + automatic snapshot
- Outliner / Corkboard view (`Ctrl-Q O`) of Draft chapters and scenes with status, POV, and live word goals
- Daily session word goals and `scribe stats` breakdowns (by POV, status, chapter)
- External data-driven YAML extensibility:
  - User custom themes (`themes/<name>.yaml`)
  - Per-project saved Ledger query presets (`queries.yaml`)
  - Reusable custom Papyrus Window presets (`schemas/presets.yaml`)

## Track C — Scribe CLI & Distribution Ecosystem
- Shell completions (`zsh`, `bash`, `fish`) shipped via the Homebrew formula
- `scribe doctor` workspace health audit (evicted `.icloud` stubs, unresolved `[[WikiLinks]]`, schema issues, orphan files, `.trash/` summary)
- Official PyPI release (`pipx install rocin`) alongside Homebrew Tap
- Project-level compile & book typesetting profiles (`compile.yaml`) for HTML, Typst PDF, and EPUB

## Track D — Opt-In Writing Craft Extras
- Optional local spellcheck / repeated-word highlighting toggle
- Quick-capture OS/Raycast wrapper invoking `scribe quick`

## Track E — Cross-Device & iPad Continuity (`v1.0+`)
- Documented iPad hardware-keyboard workflow (iCloud Drive Markdown sync + Apple Shortcuts quick-capture)
- Frozen, documented plain-text file-format contract (`binder.yaml`, `schemas/`, `queries.yaml`, `themes/`, `compile.yaml`, `.snapshots/`, `.trash/manifest.yaml`)
- Native SwiftUI iPad/iOS companion app using `NSFileCoordinator` over `iCloud Drive/Scribe/` (with Rocinante & *Don Quixote*-inspired palettes)
