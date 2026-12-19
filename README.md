# Rocin

**WordStar 4.0 chords · Scrivener-style Binder · Papyrus YAML Workspace · Scribe CLI**

[![CI](https://github.com/Ganymede-Lab/rocin/actions/workflows/ci.yml/badge.svg)](https://github.com/Ganymede-Lab/rocin/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Ganymede-Lab/rocin?color=2a2621&style=flat-square)](https://github.com/Ganymede-Lab/rocin/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-575045?style=flat-square)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-8a806e?style=flat-square)](pyproject.toml)
[![Website](https://img.shields.io/badge/docs-GitHub%20Pages-2a2621?style=flat-square)](https://ganymede-lab.github.io/rocin/)

**Rocin** (*rocín* — workhorse) is a distraction-free, keyboard-first terminal word processor for long-form writing, worldbuilding, and plain-text knowledge management. It combines:

- **The Papyrus Workspace (`rocin`)** — a centered, Clean Prose writing canvas with a live YAML Header Strip, a Scrivener-style hierarchical Binder, an editable Reference Split, YAML-driven **Papyrus Decks** (`Ctrl-O P`), bidirectional `[[WikiLinks]]` & Backlinks, and 6 eye-friendly themes anchored by warm paperback **`paper`** and low-blue **`sepia-night`**.
- **The Scribe CLI (`scribe`)** — a fast standalone command-line tool sharing Rocin's exact core engine for instant note capture, custom YAML tagging, **Ledger** `TABLE`/`LIST` queries, schema validation, plain-file snapshots, and manuscript compilation.

> **Live Showcase & Guide:** [ganymede-lab.github.io/rocin](https://ganymede-lab.github.io/rocin/)

![Rocin three-pane terminal writing workspace with Binder, Papyrus live YAML Header Strip, and Reference Split](docs/assets/hero-papyrus.jpg)

---

## Highlights

### The Papyrus Sheet & Papyrus Decks
- **Clean Prose + Live YAML Header Strip (`Ctrl-O Y`):** Raw frontmatter stays out of your way while live widgets (status, POV character, star ratings, and real-time `Word Goal` progress bars) tick forward on every keystroke.
- **Papyrus Decks (`Ctrl-O P`):** Declarative YAML-driven contextual card stacks combining editable widgets, live-updating **Ledger** tables, and 1-keystroke safe actions (`1`–`9`). Choose presets at note creation (`research-hub`, `scene-command`, `revision-desk`, `custom`), customize any deck visually with **Deck Builder (`[C]`)**, or define multiple switchable decks via `papyrus.decks:` (legacy `papyrus.windows:` remains supported as a compatibility fallback).
- **8 Declarative YAML UI Widgets (`Ctrl-K Y`):** `select`, `link` (live entity autocomplete), `progress` (`mode: words` word goals & `mode: value` progress meters), `rating`, `toggle`, `number`, `list`, and `text`.
- **In-App Custom Note Types (`Ctrl-N` in `Ctrl-K N`):** Fish-shell ghost autocomplete (`→`) + instant custom Note Type creation (e.g. `steeds`, `places`, `faction`) that scaffolds both `templates/<type>.md` and `schemas/<type>.yaml` and surfaces a new Binder section automatically.
- **Bidirectional `[[WikiLinks]]` & Backlinks (`Ctrl-Q L` / `Ctrl-K L`):** Follow `[[Note]]` links under the cursor straight into Reference Split, create notes on the fly from unresolved links, and browse both prose and YAML frontmatter backlinks.
- **Revision Superpowers (`Ctrl-O M`, `Ctrl-Q A`, `Ctrl-Q O`):** Toggle a read-only **Live Markdown & Inline Ledger Preview** (`Ctrl-O M`), run **Project-Wide Find & Replace** (`Ctrl-Q A`) with preview and automatic `.snapshots/` backups, scan and reorder chapters/scenes in the **Outliner / Corkboard** (`Ctrl-Q O`), track live **session word deltas**, and customize via declarative `themes/*.yaml`, `queries.yaml`, and `schemas/presets.yaml`.

![Papyrus Scene Deck modal with editable YAML widgets, Draft Scenes table, and quick actions](docs/assets/papyrus-deck.jpg)

### The Scribe CLI (`scribe`)
Everything in Rocin is plain-text Markdown + YAML, so **`scribe`** works natively in any terminal, script, or Vim/Neovim workflow. Spin up the built-in *Don Quixote* demo project (`la-mancha`) and try it right away:

```bash
# Create the built-in Don Quixote demo project (or launch directly with: rocin --demo)
scribe projects demo

# Create notes & scenes with arbitrary YAML frontmatter
scribe -p la-mancha new "The Inn of Juan Palomeque" -t places --set region="La Mancha" --no-edit

# Zero-friction scratchpad capture
scribe -p la-mancha quick "Check how many windmills stood on the ridge" :research

# Run Ledger queries (TABLE / LIST, WHERE, SORT, LIMIT, --from-note, --json)
scribe -p la-mancha query 'TABLE title, status, pov, word_count FROM draft SORT title ASC'
scribe -p la-mancha query --from-note "Manuscript Ledger"

# Manage & validate declarative YAML UI schemas (catches broken entity links & bad options)
scribe -p la-mancha schemas list
scribe -p la-mancha schemas edit steeds
scribe -p la-mancha schemas validate

# Plain-file iCloud-safe snapshots, manuscript stats, recoverable trash & ordered compile
scribe -p la-mancha stats
scribe -p la-mancha snapshot "Windmills" -l before-rewrite
scribe -p la-mancha trash list
scribe -p la-mancha compile -f html --title "Don Quixote"
```

### Safe by Design
- **Plain-text Markdown + round-trip YAML:** Zero proprietary database lock-in.
- **iCloud-safe:** Detects macOS `.icloud` evicted stubs, materializes via `brctl download`, never prunes offloaded scenes from `binder.yaml`, and guards against multi-device overwrites with `mtime_ns` conflict snapshots.
- **Strict declarative security:** Zero `eval()` or shell execution in Ledger queries or Papyrus Deck actions; strict workspace path confinement and symlink refusal.

---

## Installation

### Homebrew (macOS & Linux — Recommended)

Installs `rocin`, the standalone `scribe` CLI, and both manual pages (`man rocin`, `man scribe`):

```bash
brew install ganymede-lab/tap/rocin
```

### pipx (Python 3.11+)

```bash
pipx install git+https://github.com/Ganymede-Lab/rocin.git@v0.8.2
```

Or install locally from a clone:

```bash
git clone https://github.com/Ganymede-Lab/rocin.git
cd rocin
pipx install -e .
```

### Workspace Location, Git Repos & Directory Layout
Work wherever your writing already lives—**any local folder or GitHub repository**, **iCloud Drive**, or **`~/Rocin/`**:

```bash
# Open or initialize any local folder or Git repo directly
cd ~/repos/my-novel
rocin .                        # prompts to initialize (and add exports/ & .trash/ to .gitignore)
scribe init --gitignore        # or initialize non-interactively from the CLI
scribe list                    # auto-detects binder.yaml in the current repo (or use: scribe -C <path>)

# Switch default storage location anytime (no shell env vars required)
scribe projects storage local  # auto | icloud | local (~/Rocin) | custom <path>
```

Inside Rocin, press **`Ctrl-K P`** to switch between iCloud projects and linked Git/local folders (`[O]` Open/Link Folder · `[U]` Unlink · `[S]` Default Storage). By default (`auto`), macOS with iCloud Drive uses **iCloud Drive / Scribe** (`~/Library/Mobile Documents/com~apple~CloudDocs/Scribe/`) and Linux / non-iCloud Macs use `~/Rocin/`. You can still override via `export ROCIN_DIR="$HOME/Rocin"`.

Every project is ordinary plain-text Markdown + YAML (Git-friendly and readable in Vim, iA Writer, Obsidian, or Zettlr):

```text
<ROCIN_DIR>/
├── config.yaml                  # Theme, help level, active project, opt-in trash_retention_days
├── templates/                   # Shared Markdown templates
├── schemas/                     # Shared YAML UI widget schemas
└── projects/<project-name>/
    ├── binder.yaml              # Hierarchical Draft Parts/Chapters/Scenes ordering
    ├── draft/                   # Ordered manuscript scenes (.md)
    ├── characters/              # Character sheets (.md)
    ├── timelines/               # Timelines (.md)
    ├── <custom-type>/           # Per-project Note Types (e.g. steeds/, places/)
    ├── templates/ & schemas/    # Per-project custom templates & YAML widget schemas
    ├── .snapshots/              # Plain-file diffable milestone & conflict snapshots
    ├── .trash/                  # Recoverable Trash archive + manifest.yaml (Ctrl-K T / scribe trash)
    ├── exports/                 # Compiled manuscripts (.md, .html, .pdf, .docx, .epub)
    └── scratchpad.md            # Instant quick-capture scratchpad
```

> **Backups:** Because everything is plain text, you can initialize a Git repository inside any project folder or back up `<ROCIN_DIR>` with Time Machine / Syncthing alongside iCloud Drive.

---

## Essential WordStar Chords

Press **`Ctrl-J`** or **`F1`** to cycle WordStar Help Levels (`0` Pure Prose · `1` Compact Ribbon · `2` Full Command Summary). Two-key chords like `Ctrl-K N` mean: press `Ctrl+K`, release, then press `N`.

| Chord | Command |
| :--- | :--- |
| `Ctrl-K N` / `F` / `M` | New Note (Note Type + Deck preset) · New Chapter Folder · Move to Folder |
| `Ctrl-K U` / `J` / `R` / `X` / `T` | Reorder Up/Down · Rename · Safe Trash (backlink warning) · Trash & Recovery Modal |
| `Ctrl-K Y` / `L` | YAML Properties UI Widgets · Links & Backlinks Modal |
| `Ctrl-K B` / `H` / `C` | Snapshot Scene · Snapshot History / Diff / Restore · Compile (`[O]` Open / `[R]` Finder) |
| `Ctrl-K S` / `D` / `Q` / `P` | Save · Save & Quit · Quit · Switch / Create Project |
| `Ctrl-Q B` / `E` / `V` (`F2`/`F3`/`F4`) | Focus Binder · Focus Papyrus · Focus Reference Split (`Esc` returns to Papyrus) |
| `Ctrl-Q D` / `L` / `P` / `F` | Ledger Table · Follow `[[Link]]` (or create) · Quick Open / YAML Filter · Find (`Ctrl-L` Next) |
| `Ctrl-O P` / `Y` / `F` / `T` / `Z` | Papyrus Deck · Toggle YAML Header Strip · Raw YAML Toggle · Cycle Theme · Zen Mode |
| `Ctrl-P B` / `S` / `H` / `Q` / `D` | `**Bold**` · `*Italic*` · Cycle Heading · Blockquote · Scene Break (`* * *`) |

Full manual pages are included in [`man/rocin.1`](man/rocin.1) and [`man/scribe.1`](man/scribe.1).

---

## Terminal & `tmux` Compatibility

Rocin automatically disables terminal `IXON` flow control on startup (restoring it on exit) so `Ctrl-Q` and `Ctrl-S` reach the editor cleanly without freezing output.

| Environment | WordStar Chords (`^K`/`^Q`/`^O`/`^P`) | Notes |
| :--- | :--- | :--- |
| macOS Terminal.app / iTerm2 | Full support | Works out of the box; `F1`–`F4` supported |
| Ghostty / Kitty / WezTerm / Alacritty | Full support | Full true-color `paper` & `sepia-night` rendering |
| `tmux` (default `Ctrl-B` prefix) | Full support | No conflict with `^K`/`^Q`/`^O`/`^P` (`set -g extended-keys on` optional) |
| GNU `screen` (default `Ctrl-A` prefix) | Full support | No conflict with Rocin chords |

---

## Status, Testing & Known Limitations

- **Status (`0.x` Beta):** Rocin is actively developed in `0.x` releases—see [`ROADMAP.md`](ROADMAP.md) for upcoming milestones and [`CHANGELOG.md`](CHANGELOG.md) for release history. Your writing is always plain Markdown + YAML, so you can open or migrate your files at any time.
- **Security & Threat Model:** See [`SECURITY.md`](SECURITY.md) for workspace path confinement, symlink refusal, declarative zero-`eval()` guarantees, and `.icloud` stub safety.
- **Known Limitations:** Terminal-first UI (not a WYSIWYG page-layout editor); PDF export requires optional `typst` and DOCX/EPUB require optional `pandoc`; simultaneous offline edits to the exact same file on two devices can produce an iCloud conflict copy.
- **Test Suite (90 automated tests across CI):** Covers core Binder/frontmatter, external workspaces & Git repos, default storage settings, Ledger queries, Papyrus Decks, WikiLinks, Trash/recovery, first-run onboarding, security confinement, `.icloud` / `SF_DATALESS` offline stubs, corrupted YAML recovery, simulated-writer chaos & disconnect scenarios, Unicode/accented prose, and 500-note workspace scale:

```bash
python3 -m unittest discover -s tests -v
```

## License

[MIT License](LICENSE) © 2026 Kevin Kennedy
