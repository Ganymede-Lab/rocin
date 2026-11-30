# Rocin Design Philosophy & Canonical Vocabulary

This document defines Rocin's canonical product terminology, spatial UI model, and cross-platform design philosophy across **Terminal (`rocin`)**, **CLI (`scribe`)**, **iPadOS**, and **iOS (iPhone)**. It serves as the shared contract for both the Python/Textual codebase (`0.x` → `1.0`) and the future native SwiftUI companion app.

---

## 1. Core Philosophy: The Physical Desk Model

Rocin is a plain-text-first writing studio built around a simple spatial metaphor:

- **Your Binder** holds the manuscript and worldbuilding materials in an ordered, portable folder tree.
- **Your Papyrus Sheet** is the single clean page sitting on the desk in front of you—free of raw YAML clutter, with a compact **Header Strip** at the top showing live status, POV, and word-goal progress.
- **Your Papyrus Deck** is the stack of YAML-driven contextual cards anchored *to* that Sheet—combining curated properties, live **Ledger** tables, and 1-key actions so you can inspect, query, cross-reference, and act without ever leaving your draft.
- **100% Plain-Text Parity:** Every device (macOS/Linux terminal, iPad, iPhone) reads and writes the exact same Markdown + YAML workspace (`iCloud Drive/Scribe/` or `ROCIN_DIR`) with zero proprietary databases and zero code execution (`eval()`-free).

---

## 2. Canonical Vocabulary

To keep the mental model crisp across keyboard-driven terminals and compact mobile touchscreens, **"Papyrus" is reserved strictly for the two spatial surfaces: `Papyrus Sheet` and `Papyrus Deck`.**

| Canonical Term | Definition | Notes & Rules |
| :--- | :--- | :--- |
| **Rocin** | The writing application & ecosystem | Terminal TUI (`rocin`) and future native iPadOS/iOS app. |
| **Scribe** | The standalone CLI companion (`scribe`) | Terminal/automation tool sharing `rocin.core`; not surfaced as a separate brand in iOS UI. |
| **Binder** | Project tree & ordered Draft hierarchy (`binder.yaml`) | Holds Draft parts/chapters/scenes, Note Type folders, Scratchpad, and Trash. |
| **Papyrus Sheet** | The active Clean Prose editor surface | Displays the note's prose with raw YAML hidden by default and the compact **Header Strip** pinned above the text. |
| **Header Strip** | Compact 1–2 line live YAML status bar at the top of a Papyrus Sheet | Displays pinned widgets (status, POV, live word-goal progress bar, backlink count). Tapping/expanding it surfaces the **Papyrus Deck**. |
| **Papyrus Deck** | A YAML-driven contextual view / card stack anchored to the active Papyrus Sheet | Bundles up to 3 zones: curated **Properties** widgets, **Ledger** context tables, and safe declarative **Actions**. A note may define multiple switchable decks (e.g., `Scene Desk`, `Research Hub`). |
| **Deck Builder** | Visual editor for customizing a note's Papyrus Deck | Saves declarative YAML back to frontmatter (`papyrus.decks:`) without hand-editing YAML. |
| **Note Type** | A note's template + YAML schema (`scene`, `character`, `steeds`, `places`) | Stored in `templates/<type>.md` and `schemas/<type>.yaml`. Replaces *"Papyrus Type"*. |
| **Ledger** | Rocin's declarative YAML query engine & live table views | Runs ad-hoc queries (`Ctrl-Q D`, `scribe query`), heading-named ```` ```ledger ```` blocks saved inside notes, and inline rendered tables in **Preview**. |
| **Reference** | Secondary note lookup alongside the active Papyrus Sheet | Rendered as a **Reference Split** on wide screens (Terminal / iPad) and as a **Reference** card inside the Deck on iPhone. |
| **Preview** *(Track B)* | Read-only formatted Markdown view with live inline **Ledger** tables | Swaps with Reference Split on Terminal/iPad (`Ctrl-O M`); reading-mode toggle on iPhone. Not a WYSIWYG editor. |
| **Snapshots** | Plain-file timestamped backups in `.snapshots/` | Diffable and non-destructively restorable across all platforms. |
| **Trash** | Recoverable archive in `.trash/` with `.trash/manifest.yaml` | Tracks original path & Draft Binder membership; warns on incoming backlinks; manual retention by default. |
| **Scratchpad** | Append-only quick-capture note (`scratchpad.md`) | Shared across `Ctrl-Q S`, `scribe quick`, and Apple Shortcuts on iPhone/iPad. |

### Retired Terms (Do Not Use in User-Facing UI or Docs)
- ~~**Papyrus Window / Window Builder**~~ → Use **Papyrus Deck** / **Deck Builder**.
- ~~**Papyrus Type**~~ → Use **Note Type**.
- ~~**Dataview**~~ → Use **Ledger**.

> **Backward Compatibility Rule:** Existing user files using `papyrus.windows:` in YAML frontmatter or ```` ```dataview ```` / ```` ```rocin ```` fenced blocks remain supported silently as read/parse aliases so older manuscripts never break.

---

## 3. Cross-Platform Spatial Architecture

The same vocabulary maps cleanly across three screen classes without compromising feature parity:

| Surface | Terminal (`rocin`) | iPadOS (SwiftUI) | iOS / iPhone (SwiftUI) |
| :--- | :--- | :--- | :--- |
| **Binder** | Left pane (`F2` / `Ctrl-Q B`) | `NavigationSplitView` sidebar | **Full-screen dynamic root view** (not a cramped slide-over overlay) |
| **Papyrus Sheet** | Center pane (`F3` / `Ctrl-Q E`) with Header Strip | Center writing canvas with Header Strip | **Primary full-screen writing view** with compact YAML Header Strip at top |
| **Papyrus Deck** | Wide overlay modal (`Ctrl-O P`, `[`/`]` cycle decks, `[C]` Deck Builder) | Popover / inspector card stack | **Primary in-sheet navigation catalyst:** Deck views (expanded status/properties, Scene Desk, Research Hub, Ledger, Reference) layer over the Sheet while keeping the Sheet visibly anchored behind them so the writer never feels pulled out of their draft |
| **Reference / Preview** | Right split pane (`F4` Reference / `Ctrl-O M` Preview) | Side-by-side split column | Deck card (Reference peek) or reading-mode toggle (Preview) |
| **Ledger** | Modal (`Ctrl-Q D`), `scribe query`, & inline in Preview | Split / full table view & inline in Preview | Deck card / dedicated table view & inline in Preview |

### iPhone Navigation Principle
On iPhone's narrow viewport, side-by-side splits do not scale and nested drill-down menus break writing flow. Instead:
1. **Binder → Papyrus Sheet** is the single primary navigation transition.
2. Once inside a **Papyrus Sheet**, the **Papyrus Deck** acts as the unified hub for every contextual view (expanded YAML properties, Ledger queries, Research Hub, Reference lookup, quick actions).
3. Deck presentations must visually communicate that the **Papyrus Sheet remains live underneath** (e.g., layered card-stack / sheet geometry with the Sheet's edge tucked behind), preserving spatial continuity while delivering full Terminal/iPad feature parity.

---

## 4. Shared Plain-Text File Contract (Terminal ↔ SwiftUI)

All clients operate directly on the same workspace folder (`iCloud Drive/Scribe/` on Apple devices using `NSFileCoordinator` and `.icloud` stub awareness; `~/Rocin/` or `ROCIN_DIR` on Linux/local):

```text
<ROCIN_DIR>/
├── config.yaml                  # Theme, help level, active project, trash_retention_days
├── templates/                   # Global Note Type templates (<type>.md)
├── schemas/                     # Global Note Type schemas (<type>.yaml)
└── projects/<project-name>/
    ├── binder.yaml              # Ordered Draft hierarchy
    ├── draft/                   # Ordered manuscript scenes (.md)
    ├── characters/              # Built-in Note Type folder
    ├── timelines/               # Built-in Note Type folder
    ├── <custom-note-type>/      # Auto-discovered Note Type folders
    ├── templates/ & schemas/    # Per-project Note Type overrides
    ├── .snapshots/              # Plain-file milestone & conflict snapshots
    ├── .trash/                  # Archived notes + manifest.yaml
    ├── exports/                 # Compiled outputs
    └── scratchpad.md            # Quick-capture file
```

### Frontmatter Deck Schema (`papyrus.decks:`)
- Primary key going forward: `papyrus.decks: [...]` (with `papyrus.pinned: [...]` for Header Strip fields).
- Legacy alias permanently supported: `papyrus.windows: [...]`.
- All Deck widgets, Ledger queries, and actions remain strictly declarative—zero scripting, `eval()`, or shell commands.

---

## 5. Track B Terminology Alignment Checklist (Python TUI)

When kicking off Track B (`v0.7.0`), align the existing TUI codebase with this vocabulary while keeping full backward compatibility:
- [ ] Support `papyrus.decks:` as primary YAML key (keep `papyrus.windows:` as silent alias) and update `demo.py` (`la-mancha`).
- [ ] Rename UI strings: `Papyrus Window` → `Papyrus Deck`, `Papyrus Window Builder` → `Deck Builder`, `[C] Customize Window` → `[C] Customize Deck`, `Window Title` → `Deck Title`.
- [ ] Rename UI strings: `Papyrus Type` → `Note Type` across `NewNoteModal`, `CreateNoteTypeModal`, docs, and manpages.
- [ ] Use **Papyrus Sheet** consistently when referring to the center writing canvas in help text, docs, and Track B **Preview** (`Ctrl-O M`) copy.
