# Rocin

**WordStar 4.0 chords · Scrivener-style Binder · Papyrus YAML Workspace · Scribe CLI**

[![Version](https://img.shields.io/badge/version-0.5.0-2a2621?style=flat-square)](CHANGELOG.md)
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

### The Papyrus Canvas & YAML Decks
- **Clean Prose + Live YAML Header Strip (`Ctrl-O Y`):** Raw frontmatter stays out of your way while live widgets (status, POV character, star ratings, and real-time `Word Goal` progress bars) tick forward on every keystroke.
- **Papyrus Pop-Up Decks (`Ctrl-O P`):** Declarative YAML-framed windows combining editable widgets, live-updating **Ledger** tables, and 1-keystroke safe actions (`1`–`9`). Choose presets at note creation (`research-hub`, `scene-command`, `revision-desk`, `custom`), customize any window visually with **`[C]`**, or define multiple switchable windows via `papyrus.windows:`.
- **8 Declarative YAML UI Widgets (`Ctrl-K Y`):** `select`, `link` (live entity autocomplete), `progress` (`mode: words` word goals & `mode: value` progress meters), `rating`, `toggle`, `number`, `list`, and `text`.
- **In-App Custom Papyrus Types (`Ctrl-N` in `Ctrl-K N`):** Fish-shell ghost autocomplete (`→`) + instant custom type creation (e.g. `vehicles`, `place`, `faction`) that scaffolds both `templates/<type>.md` and `schemas/<type>.yaml` and surfaces a new Binder section automatically.
- **Bidirectional `[[WikiLinks]]` & Backlinks (`Ctrl-Q L` / `Ctrl-K L`):** Follow `[[Note]]` links under the cursor straight into Reference Split, create notes on the fly from unresolved links, and browse both prose and YAML frontmatter backlinks.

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

# Plain-file iCloud-safe snapshots & ordered manuscript compile
scribe -p la-mancha snapshot "Windmills" -l before-rewrite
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
pipx install git+https://github.com/Ganymede-Lab/rocin.git@v0.5.0
```

Or install locally from a clone:

```bash
git clone https://github.com/Ganymede-Lab/rocin.git
cd rocin
pipx install -e .
```

### Workspace Location
On macOS with iCloud Drive enabled, Rocin stores projects in iCloud Drive (`~/Library/Mobile Documents/com~apple~CloudDocs/Scribe/`, shown in Finder as **iCloud Drive / Scribe**). On Linux or macOS machines without iCloud Drive, Rocin automatically falls back to `~/Rocin/`. Override anytime via:

```bash
export ROCIN_DIR="$HOME/Rocin"
```

---

## Essential WordStar Chords

Press **`Ctrl-J`** or **`F1`** to cycle WordStar Help Levels (`0` Pure Prose · `1` Compact Ribbon · `2` Full Command Summary).

| Chord | Command |
| :--- | :--- |
| `Ctrl-K N` / `F` / `M` | New Note (Type + Window preset) · New Chapter Folder · Move to Folder |
| `Ctrl-K U` / `J` / `R` / `X` | Reorder Up/Down · Rename (updates YAML + heading) · Safe Trash (`.trash/`) |
| `Ctrl-K Y` / `L` | YAML Properties UI Widgets · Links & Backlinks Modal |
| `Ctrl-K B` / `H` / `C` | Snapshot Scene · Snapshot History / Diff / Restore · Compile (`[O]` Open / `[R]` Finder) |
| `Ctrl-K S` / `D` / `Q` / `P` | Save · Save & Quit · Quit · Switch / Create Project |
| `Ctrl-Q B` / `E` / `V` (`F2`/`F3`/`F4`) | Focus Binder · Focus Papyrus · Focus Reference Split (`Esc` returns to Papyrus) |
| `Ctrl-Q D` / `L` / `P` / `F` | Ledger Table · Follow `[[Link]]` (or create) · Quick Open / YAML Filter · Find (`Ctrl-L` Next) |
| `Ctrl-O P` / `Y` / `F` / `T` / `Z` | Papyrus Deck · Toggle YAML Header Strip · Raw YAML Toggle · Cycle Theme · Zen Mode |
| `Ctrl-P B` / `S` / `H` / `Q` / `D` | `**Bold**` · `*Italic*` · Cycle Heading · Blockquote · Scene Break (`* * *`) |

Full manual pages are included in [`man/rocin.1`](man/rocin.1) and [`man/scribe.1`](man/scribe.1).

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

[MIT License](LICENSE) © 2026 Kevin Kennedy
