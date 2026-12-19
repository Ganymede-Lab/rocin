# Rocin Roadmap

Rocin is developed iteratively in plain-text-first milestones. All files remain portable Markdown + YAML across versions. See [`DESIGN.md`](DESIGN.md) for the canonical cross-platform vocabulary (**Binder**, **Papyrus Sheet**, **Papyrus Deck**, **Note Type**, **Ledger**) shared across Terminal, iPadOS, and iOS.

## Track A — Foundation, Recovery & Scale (`v0.6.0` — Shipped)
- [x] Built-in *Don Quixote* (`la-mancha`) demo project (`rocin --demo`, `scribe projects demo`)
- [x] `mtime_ns` + size in-memory note cache in `Workspace` for 500+ note libraries
- [x] Trash manifest, 1-key Restore (`Ctrl-K T`, Binder `Trash (N)`), incoming backlinks warning, opt-in `trash_retention_days`, and `scribe trash [list | restore | empty --older-than]`
- [x] Palette-driven CSS theme generator (`src/rocin/tui/themes.py`) and modular `src/rocin/tui/modals/` package
- [x] Internal `rocin.core.ledger` module alignment & auto-derived CLI long flags
- [x] GitHub Actions CI matrix (macOS + Linux, Python 3.11–3.14) + stress, corrupted YAML, and Unicode tests
- [x] Public `ROADMAP.md`, `SECURITY.md`, terminal/`tmux` compatibility table, and Homebrew tap bump script

## Workspaces Anywhere & Storage Freedom (`v0.7.0` — Shipped)
- [x] Open any local folder or cloned Git repository directly (`rocin .`, `rocin ~/repos/my-novel`, `rocin --init [--gitignore]`, `scribe -C / --dir <path>`, `scribe init [--gitignore]`)
- [x] `git`-style current-directory auto-detection (`binder.yaml` discovery when running bare `rocin` or `scribe` inside an initialized repo)
- [x] Linked external folders & Git repos in `Ctrl-K P` (`[O]` Open/Link, `[U]` Unlink, `[git]` Binder badge) and `scribe projects link | unlink`
- [x] Machine-local default storage selector (`~/.config/rocin/settings.yaml`, `Ctrl-K P` `[S]`, `scribe projects storage [auto|icloud|local|custom]`) alongside `ROCIN_DIR`
- [x] Safe initialization confirmation + opt-in Git `.gitignore` helper (`exports/`, `.trash/`) in `WelcomeModal` (`[3]`) and `Ctrl-K P`

## Track B — Novel & Revision Superpowers (`v0.8.0` — Shipped)
- [x] **Live Markdown & Inline Ledger Preview (`Ctrl-O M`):** Toggleable read-only right-hand preview of the active note (swapping with Reference Split while active) that renders Markdown prose and evaluates embedded ```` ```ledger ```` blocks inline as live formatted tables, refreshing cleanly on save or idle (not a WYSIWYG editor)
- [x] **Project-Wide Find & Replace (`Ctrl-Q A`):** Search across scenes and notes in the active project with explicit match preview, optional YAML frontmatter scope, and automatic pre-replace `.snapshots/` safety backup
- [x] **Outliner / Corkboard View (`Ctrl-Q O`):** Scannable Draft Binder overview of chapters and scenes showing status, POV, and live word-goal progress bars with keyboard reordering (`U`/`J`)
- [x] **Session Word Goals & `scribe stats`:** In-memory session word delta in the editor chrome plus CLI `scribe stats [--json]` breakdowns by POV, status, and chapter
- [x] **Data-Driven YAML Extensibility (strictly declarative, zero code execution):**
  - User custom themes (`themes/<name>.yaml`)
  - Per-project saved Ledger query presets (`queries.yaml`)
  - Reusable custom Papyrus Deck presets (`schemas/presets.yaml`)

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
