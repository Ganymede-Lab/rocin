# Changelog

All notable changes and additions to **Rocin** (and its integrated **`scribe`** CLI) are tracked in this file.

## [0.8.3] — 2026-12-30

### Fixed
- **Data Safety, Write Barriers & Concurrency (Audit Phase 1):**
  - Fixed `scribe projects use <path>` `NameError` by importing `_resolve_external_dir`, and added missing `Any` import in `tui/launcher.py`.
  - Added `_flush_dirty_editors()` / `_has_dirty_editors()` write barriers gating document switches, project switches, destructive modals, and app exit, and distinguished `Ctrl-K Q` (confirm if dirty) from `Ctrl-K D` (flush & quit or confirm).
  - Removed all fake optional `PyYAML` `ImportError` fallbacks and the `_fallback_parse_yaml()` security bypass across `core/{frontmatter,binder,workspace,schemas,templates,trash}.py`, refusing to flatten or clobber malformed YAML on write paths.
  - Fixed `inject_tags_into_rendered()` for YAML block-list and flow-list `tags:`, fixed off-by-one BOM slicing in `core/search.py`, and preserved batch snapshot `label`/`snapshot_label` in `core/papyrus.py`.
  - Fixed macOS `SF_DATALESS` and `.icloud` stub trashing, listing, and restoration in `core/trash.py` with `fcntl.flock` manifest locking.
  - Normalized relative paths in `ensure_no_symlink_components()` before walking symlink components, preserved file permissions (`0o644` default) in `atomic_write_text()`, reported external-conflict backup failures honestly, and added `atomic_create_unique_text()` (`O_CREAT|O_EXCL`) + SHA-256 snapshot path disambiguation.
- **Core Engines & `RocinEditor` Internals (Audit Phase 2):**
  - Replaced `RocinEditor` `_baseline_text` sentinel and redundant full-string joins with integer `_content_version` tracking, made `serialize_full_text()` and `move_cursor_to_body()` strictly read-only, preserved cursor row on frontmatter toggles, and rewrote `find_next()` over `TextArea.document` lines (fixing offset-0 and Unicode case-folding edge cases).
  - Hardened state integrity: deep-copied `Note.meta` in `_note_cache`, moved `_schema_cache` onto `Workspace` with deep copies, backed up corrupt `binder.yaml` to `binder.yaml.corrupt`, added `"themes"` to reserved non-note directories/template names, and added `Note.load_error`.
  - Improved `core/compiler.py` (demoting scene-level `#` headings, deduplicating SMF HTML author, protecting inline code spans in HTML export, escaping Typst syntax characters, staging Typst/Pandoc temp files in `TemporaryDirectory()`) and `core/ledger.py` (pre-compiling `WHERE` predicates even on 0 notes, fixing `_unquote()` escaped backslashes, keeping nulls last in `SORT DESC`, collapsing multiline cells).
- **TUI & CLI Architecture Solidification (Audit Phase 3):**
  - Unified post-mutation editor/Binder/preview syncing via `_sync_after_disk_change()`, migrated `ProjectModal`/`PropertiesModal`/`PapyrusDeckModal` list rebuilds to race-free `async` `ListView` updates, replaced UI string-scraping hacks with typed `_ProjectEntry` and `_error_field`, and rewrote `OutlinerModal._collect_rows()` as a single bottom-up pass.
  - Fixed live hot-reloading of edited `themes/*.yaml` files across `RocinApp` stylesheet sources and `RocinEditor`, unified WordStar chord dispatch onto a single `_process_chord_key()` state machine, added `RocinAppProtocol` typing for controller mixins, preserved concurrent CLI keys in `_save_preferences()`, cleared Preview on `cmd_focus_reference()`, and ensured Zen Mode restores Preview and never persists `help_level: 0`.
  - Extracted `core/config.py` to break circular imports, pointed `rocin` entry point directly at `rocin.tui.launcher:main` with fail-fast unknown `--project` checks and mutually exclusive startup mode flags, stopped `cli/parser.py` `normalize_argv()` at `--`, handled attached `-p<val>` flags, respected `$VISUAL` before `$EDITOR`, and added top-level CLI error handling.
  - Expanded automated regression test suite to **115 passing tests** (`tests/test_phase{1,2,3}_solidification.py` + GitHub oversized-note coverage).

## [0.8.2] — 2026-12-19

### Changed
- **Canonical Vocabulary & `papyrus.decks:` Alignment (`DESIGN.md`):**
  - Updated `resolve_papyrus_decks()` and the Header Strip widget resolver (`format_papyrus_hud_fields()`) to read **`papyrus.decks:`** as primary while silently preserving **`papyrus.windows:`** as a backward-compatible fallback.
  - Updated Deck Builder saving to preserve `papyrus.decks:` on canonical multi-deck notes and `papyrus.windows:` on legacy notes.
  - Aligned user-facing TUI copy, `la-mancha` demo Scene 1, `README.md`, and `man/rocin.1` to canonical **Papyrus Sheet**, **Papyrus Deck**, **Deck Builder**, and **Note Type** terminology (keeping internal compatibility aliases intact).

### Fixed
- **SnapshotModal Vanished-File & Read-Only Resilience (`tui/modals/files.py`, `core/snapshots.py`):** Guarded `_show_diff()`, `action_new_snap()`, and `action_restore()` against `(OSError, ValueError)` with workspace confinement checks, skipped vanished files during `list_snapshots()`, and fixed `restore_snapshot()` to read the source snapshot *before* writing a `pre-restore` backup so missing snapshots never leave orphan backups.
- **Dual-Pane Snapshot Restore Sync (`tui/controllers/binder_commands.py`):** Restoring a snapshot via `Ctrl-K H` now reloads both `#main-editor` and `#reference-editor` when the same file is open in both panes, and refreshes Live Preview and draft word counts.
- **CompileModal Read-Only `exports/` Handling (`tui/modals/files.py`):** Caught `OSError` alongside `(ValueError, RuntimeError)` in `CompileModal` so compiling to a read-only `exports/` directory displays an inline error instead of crashing.
- **Expanded Chaos Regression Suite (`tests/test_chaos_scenarios.py`):** Added Wave 3 regression tests covering sub-second snapshots, offline `.icloud` guards, Git merge-conflict markers, HTML `<script>` escaping, Papyrus Deck self-reference/external-edit safety, and dual-pane snapshot restores (90 total automated tests passing).

## [0.8.1] — 2026-12-19

### Fixed
- **Dirty Project Switch Crash & Data Loss (`_switch_to_project`):** Switching projects (or opening an external Git folder / changing storage root) while `#main-editor` or `#reference-editor` had unsaved edits now cancels pending preview timers, flushes dirty buffers to the *current* workspace, and clears both editor buffers before mounting the new workspace—preventing `ValueError: Refusing to access path outside root` crashes and stale cross-project Reference panes.
- **Abrupt Exit / Unmount `NoMatches` Race:** Added `on_unmount()` preview-timer teardown plus `is_mounted` / `NoMatches` guards in `RocinApp` chrome, preview, focus, and autosave handlers so rapid edits followed by immediate exit never raise `NoMatches`.
- **Read-Only & Vanished File Resilience:** `_save_editor()`, `_open_in_main()`, `_open_in_reference()`, `_check_external_updates()`, `cmd_new_note()`, `cmd_rename_node()`, `cmd_create_snapshot()`, and `_rebuild_binder_tree()` now catch `OSError` / `ValueError` gracefully, preserving `editor.dirty` and surfacing clear status-bar messages instead of crashing.
- **Dual-Pane Same-File Immediate Sync:** Saving a note open in both Papyrus and a clean Reference Split now reloads the sibling pane immediately rather than waiting for the 30-second autosave tick.
- **Markdown Frontmatter Edge Cases (`core/frontmatter.py`):**
  - Leading UTF-8 BOM (`\ufeff---`) from Scrivener/Word/Windows exports is now stripped cleanly so frontmatter parses reliably.
  - Non-frontmatter Markdown documents starting with a horizontal rule (`---`) no longer have their opening prose swallowed into frontmatter.
- **Project-Wide Find & Replace Resilience (`core/search.py`):** `apply_project_replace()` now catches per-file `(OSError, ValueError)` errors (e.g., a single read-only directory or vanished file), continues updating all writable notes, records skipped files in `ReplaceSummary.errors`, and reports skipped counts in the TUI status bar.
- **Overlong Project Name Validation (`core/projects.py`):** `validate_project_name()` now enforces a 80-character maximum, returning a clean `ValueError` instead of an OS `ENAMETOOLONG` error.
- **Chaos Regression Suite:** Added `tests/test_chaos_scenarios.py` covering 12 core + async TUI simulated-writer edge-case scenarios (84 total tests passing).

## [0.8.0] — 2026-12-19

### Added
- **Live Markdown & Inline Ledger Preview (`Ctrl-O M`):** Toggleable read-only right-hand preview pane (`core/preview.py`) that swaps cleanly with Reference Split while active, hides frontmatter, evaluates embedded ```` ```ledger ```` (and ```` ```dataview ```` / ```` ```rocin ````) blocks inline as live GFM Markdown tables or lists, and refreshes automatically on open, save, or idle (`0.45s` debounce).
- **Project-Wide Find & Replace (`Ctrl-Q A`):** Search and replace literal text across all workspace notes or Draft scenes (`core/search.py`, `modals/replace.py`) with live match previews, safe body-only default (`F5` Scope · `F6` Case · `F7` Include YAML Frontmatter), explicit confirmation, and mandatory `.snapshots/` `pre-replace` safety backups before editing any file.
- **Outliner / Corkboard View (`Ctrl-Q O`):** Scannable Draft Binder overview (`modals/outliner.py`) showing chapters, scenes, status badges, POV, live word-goal progress bars, synopsis footer, **`U` / `J`** keyboard reordering persisted to `binder.yaml`, and **`Enter`** / **`R`** to open in Papyrus or Reference Split.
- **Session Word Goals & `scribe stats`:** Live in-memory session word delta (`[+Nw]` or `[+N/Gw]` when `session_word_goal` is configured in `config.yaml`) in the editor status bar, plus standalone CLI `scribe stats [--json]` (`core/stats.py`) with breakdowns by chapter, status, POV, and workspace note type.
- **Data-Driven YAML Extensibility (Strictly Declarative, Zero Code Execution):**
  - User custom themes via global/project **`themes/<name>.yaml`** (`core/extensibility.py`, dynamic stylesheet loading in `tui/themes.py` & `RocinEditor`, strict CSS color allowlist, works with `Ctrl-O T` and `rocin --theme <name>`).
  - Global/project saved Ledger query presets via **`queries.yaml`** (integrated directly into `Ctrl-Q D` `1`–`9` shortcuts).
  - Global/project custom Papyrus Deck presets via **`schemas/presets.yaml`** (selectable in `Ctrl-K N` `NewNoteModal`).

### Changed & Improved
- **Modular Codebase Refactoring (Zero 1,000+ Line Monoliths):**
  - Decomposed `tui/app.py` (2,024 → 671 LOC) into `tui/launcher.py` and `tui/controllers/{documents,projects,binder_commands,view_commands}.py`.
  - Decomposed `core/workspace.py` (1,529 → 806 LOC) into `core/{io_utils,templates,trash,projects}.py`, unified `FieldSpec` parsing (`parse_field_spec()`), and added mtime-keyed caching to `discover_schemas()`.
  - Split `cli.py` (1,073 LOC) into the modular `rocin/cli/` package (`common`, `notes`, `projects`, `manuscript`, `admin`, `parser`), extracted `tui/base_css.py` out of `tui/themes.py`, and split `modals/projects.py` & `modals/properties.py`.
  - Memoized `RocinEditor` `doc_title` / `word_count` and cached workspace `is_git_repo` / scratchpad paths to eliminate redundant per-keystroke parsing and syscalls.

## [0.7.1] — 2026-12-14

### Security
- **Untrusted / Cloned Git Repository Confinement Hardening:**
  - Hardened `restore_trashed_note()` (`.trash/manifest.yaml`) to reject hidden directories (e.g. `.git/hooks/`, `.env`), non-`.md` targets, `"."` parent-directory escapes, and symlinked ancestor directories before `mkdir()`, and to strip executable (`+x`) permission bits on restore.
  - Added recursive symlink-component verification (`ensure_no_symlink_components()`) across `.snapshots/`, `exports/`, `templates/`, `schemas/`, `.trash/`, and `ensure_inside_workspace()` (flipping default to `allow_global_templates=False`).
  - Prevented zero-interaction file creation through dangling symlinks in `Workspace.init()` (`scratchpad.md`, default templates) and skipped mutating `ws.init()` on read-only `scribe` CLI commands (`list`, `find`, `query`, `schemas list/validate`, `templates list`, `snapshots`, `trash list`).
  - Hardened `binder.yaml` resolution to reject hidden files (`.git/config`, `.env`), non-`.md` files, directories, and symlinked `binder.yaml`.
- **Safe Parsing, Rendering, Compiler & CLI Hardening:**
  - Added alias-rejecting, node/size-bounded `safe_load_yaml()` (mitigating YAML "billion laughs" bombs & `RecursionError`), guarded non-finite floats (`.inf`/`NaN`) against `OverflowError`, capped Binder node count (`MAX_BINDER_NODES = 5000`) and Ledger `WHERE` nesting (`MAX_WHERE_DEPTH = 32`), fixed mixed-type Ledger sorting, and eliminated quadratic/cubic ReDoS in `WIKILINK_RE` and `_SUBHEADING_RE`.
  - Wrapped TUI `DataTable` headers and cells in `rich.text.Text` with index-qualified column keys in `LedgerModal` and `PapyrusDeckModal` (preventing Rich markup injection and `DuplicateKey` crashes) and stripped ANSI/OSC terminal escapes from `scribe` CLI output.
  - Hardened `compile_manuscript()` (all-format symlink refusal, `NamedTemporaryFile`, 60s subprocess timeouts, Pandoc `-f markdown-raw_html-raw_tex-yaml_metadata_block`), gated `brctl download` to iCloud Drive, skipped automatic `trash_retention_days` purging in external Git repos, hardened `detect_cwd_project()` against `/tmp` / foreign-owned dirs, and updated `SECURITY.md`.

### Fixed
- Fixed `TypeError` when executing Papyrus Deck `run_query` actions (`note_blocks` argument), broken `interpolate_this` import in `rocin.core.dataview`, missing `_apply_active_theme()` on `TrashModal` (now inherited via `_ThemedModal`), `restore_snapshot()` note cache invalidation, `cmd_toggle_reference` iCloud guard, and `la-mancha` demo `steeds`/`places` list-style schemas and Scene 1 Papyrus Deck syntax.

## [0.7.0] — 2026-12-09

### Added
- **Workspaces Anywhere — Open Any Local Folder or Git Repository:**
  - Launch Rocin directly on any folder or cloned GitHub repository (`rocin .`, `rocin ~/repos/my-novel`, `rocin --init [--gitignore]`) with a safe initialization confirmation modal and an opt-in `.gitignore` prompt (`exports/`, `.trash/`, optional `.snapshots/`).
  - `git`-style current-directory auto-detection: running bare `rocin` or `scribe` inside any initialized project folder (or its subdirectories) automatically detects `binder.yaml`, stopping safely at `$HOME`, `ROCIN_DIR`, or a non-Rocin `.git/` root.
  - Added global `scribe -C <path>` / `--dir <path>` flag and `scribe init [path] [--gitignore] [--ignore-snapshots]` command.
- **Linked External Folders & Git Repos (`Ctrl-K P` & `scribe projects`):**
  - `ProjectModal` (`Ctrl-K P`) now lists linked external folders/Git repos alongside `global` and managed projects with `[~/path · git]` badges, accepts folder paths directly in the input field, and adds **`[O]` Open/Link Folder**, **`[U]` Unlink** (bookmarks only, never deletes files), and **`[S]` Default Storage**.
  - Added `scribe projects link <path>`, `scribe projects unlink <path>`, and `scribe projects use <name|path>`.
  - Added a `[git]` badge in the Binder header when editing inside a Git repository and `[3] Open an existing folder or Git repo` to the first-run `WelcomeModal`.
- **Machine-Local Default Storage Selector (`~/.config/rocin/settings.yaml`):**
  - Switch Rocin's default managed storage root between **Auto** (iCloud Drive on macOS if available, else `~/Rocin`), **Local (`~/Rocin`)**, **iCloud Drive**, or a **Custom folder** via `Ctrl-K P` → **`[S]`** (`StorageModal`) or `scribe projects storage [auto|icloud|local|custom [path]]` without needing shell environment variables (`ROCIN_DIR` / `SCRIBE_DIR` still takes highest precedence when set).

## [0.6.3] — 2026-12-07

### Fixed
- **Bundle Manpages in Python Wheels / `pipx` Installs (`pyproject.toml`):** Added `[tool.setuptools.data-files]` mapping `man/rocin.1` and `man/scribe.1` into `share/man/man1` so `pipx` (`>= 1.4`) and wheel installs on Linux and macOS automatically expose `man rocin` and `man scribe` alongside Homebrew installs.

## [0.6.2] — 2026-12-01

### Fixed
- **macOS iCloud Drive FileProvider (`SF_DATALESS`) Offline Crash (`TimeoutError: [Errno 60]`):**
  - Updated `is_icloud_evicted()` and `materialize_icloud_file()` in `rocin.core.icloud` to detect modern macOS FileProvider dataless files (`SF_DATALESS` / `0x40000000`) via non-materializing `os.lstat()` alongside legacy `.icloud` placeholder stubs.
  - Guarded `load_config()`, `load_note()`, `Binder.load()`, Trash manifest reads, and TUI `_ensure_local_file()` against both dataless files and `OSError` / `TimeoutError` (`Errno 60`) so `rocin` and `scribe` launch cleanly even when macOS offloaded iCloud files while offline.

## [0.6.1] — 2026-11-30

### Added
- **First-Run Welcome Modal (`WelcomeModal`):** On a fresh workspace with no existing projects or notes, bare `rocin` now greets new writers with a compact one-time choice: `[1]` open the *Don Quixote* example project (`la-mancha`) in place (no restart required), `[2]` create a new project right away, or `[3]` continue in the blank global workspace (`onboarded: true` saved in `config.yaml`).
- **Orientation Sheet inside `la-mancha` (`00-start-here.md`):** Added `Start Here — Example Project` at the top of `la-mancha`'s Draft Binder explaining that `la-mancha` is Rocin's safe sandbox, giving a 30-second tour of **Papyrus Sheet**, **Papyrus Deck**, **Ledger**, and `[[WikiLinks]]`, and showing how to start a new book (`Ctrl-K P` or `rocin --new-project`).
- **Canonical Cross-Platform Design Contract ([`DESIGN.md`](DESIGN.md)):** Documented Rocin's unified terminology (**Binder**, **Papyrus Sheet**, **Papyrus Deck**, **Note Type**, **Ledger**) and Terminal → iPadOS → iOS spatial philosophy.

### Fixed
- **Python 3.11 CLI Compatibility:** Fixed intermixed optional flags and positional `:tags` in `scribe new` on Python 3.11.
- **CI & Docs Parity:** Upgraded GitHub Actions CI to Node 24-native `actions/checkout@v6` and `actions/setup-python@v6` and added an automated version-parity gate across `README.md`, `docs/index.html`, `docs/llms*.txt`, and manpages.

## [0.6.0] — 2026-11-30

### Added
- **Built-in *Don Quixote* (`la-mancha`) Demo Project (`rocin --demo` / `scribe projects demo [--reset]`):** Explore scenes, characters, places, custom `steeds` schemas, `[[WikiLinks]]`, Papyrus Pop-up Decks, and a self-explaining `Manuscript Ledger` dashboard with zero setup.
- **Trash, Recovery & Retention (`Ctrl-K T`, Binder `Trash (N)`, `scribe trash`):**
  - Moving a note to `.trash/` records its original relative path, Draft Binder membership, timestamp, and size in `.trash/manifest.yaml`.
  - Press **`Ctrl-K T`** (or select **`• Trash (N)`** in the Binder when non-empty) to restore notes with one key (**`R`**, automatically re-inserting Draft scenes into `binder.yaml`), permanently delete single items (**`X`**), or empty trash (**`E`**) with explicit confirmations.
  - **`Ctrl-K X`** now warns when incoming `[[WikiLinks]]` or YAML links still point to the note being archived.
  - CLI parity via `scribe trash [list | restore <query> | empty [--older-than DAYS]]`, plus opt-in `trash_retention_days` (default `0`, manual only) and gentle >30-day / >20-item status nudges.
- **Heading-Aware Ledger Note Queries (`Ctrl-Q D` + `0`):**
  - `LedgerModal` now visually separates queries saved inside the open note (`From "<Note Title>" ([0] In This Note · cycle)`) from `Built-in Presets`, auto-names each ` ```ledger ` block from its nearest Markdown subheading (falling back to its `FROM` folder), and cycles cleanly across multiple embedded queries with **`0`**.
  - `scribe query --from-note` prints matching section headers when a note contains multiple Ledger blocks.
- **`rocin -p / --project` Flag:** `rocin` now accepts `-p NAME` / `--project NAME` alongside the positional `[project]` argument for seamless parity with `scribe -p`.
- **Workspace Performance Cache:** Added an `mtime_ns` + file-size in-memory note cache in `Workspace` with automatic invalidation and stale-entry pruning for snappy 500+ note libraries.
- **GitHub Actions CI, Roadmap & Trust Docs:** Added macOS + Linux Python 3.11–3.14 CI (`.github/workflows/ci.yml`), `ROADMAP.md`, `scripts/bump_homebrew_formula.py`, and expanded `README.md` with CI/release badges, workspace directory tree, terminal/`tmux` compatibility table, and Status & Known Limitations.

### Changed & Improved
- **Modular TUI Architecture:** Refactored `src/rocin/tui/themes.py` into a palette-driven CSS generator (`ThemePalette` + `render_theme_css()`), split monolithic `modals.py` into `src/rocin/tui/modals/`, aligned internal `rocin.core.ledger` exports (preserving `dataview.py` shim), auto-derived `KNOWN_LONG_FLAGS` in `cli.py`, and narrowed exception handlers.
- **Scratchpad External Append Hardening:** Ensured `append_quick()` preserves trailing newlines, indents multiline captures, and `fsync`s writes; `Ctrl-Q S` safely saves dirty buffers and reloads both panes for iPad/Shortcuts quick-capture workflows.
- **GitHub Pages UX & Accessibility:** Added chord explanation, 2-column desktop install grid, function-first Ledger copy, closing CTA, and command-only clipboard fallback while preserving WCAG AAA/AA contrast compliance.

## [0.5.0] — 2026-11-28

### Added
- **Homebrew Tap Packaging (`brew install ganymede-lab/tap/rocin`):** Packaged Rocin, Scribe CLI, and both manpages (`man rocin`, `man scribe`) for one-command installation on macOS and Linux via the `Ganymede-Lab/homebrew-tap` repository.
- **Automatic Local Workspace Fallback (`~/Rocin`):** On Linux or macOS machines without iCloud Drive enabled, `get_root_dir()` now automatically falls back to `~/Rocin` while preserving `~/Library/Mobile Documents/com~apple~CloudDocs/Scribe/` on macOS systems with iCloud Drive and explicit `ROCIN_DIR` / `SCRIBE_DIR` overrides.

## [0.4.12] — 2026-11-28

### Changed
- **Renamed Rocin's query engine & table view to Ledger (`Ctrl-Q D` / ```` ```ledger ````):** Gave Rocin's declarative YAML query engine its own distinct name (**Ledger**) across the TUI (`Ledger — <project>`, `^Q D Ledger`), `scribe query` CLI, manpages, README, and GitHub Pages to avoid confusion with the Obsidian Dataview plugin. Existing ```` ```dataview ```` and ```` ```rocin ```` fenced blocks remain supported as seamless compatibility aliases.

## [0.4.11] — 2026-11-28

### Added
- **One-Key Open & Reveal for Compiled Manuscripts (`CompileModal` + Clickable Message Bar):**
  - After compiling (`Ctrl-K C`), `CompileModal` now displays the compiled path formatted clearly for Finder (`iCloud Drive/Scribe/...`) with instant **`[O] Open File`** (opens HTML in browser / PDF in Preview) and **`[R] Reveal in Finder`** (`open -R`), strictly confined to `exports/`.
  - Clicking the bottom message bar after a compile also opens the compiled file directly.

## [0.4.10] — 2026-11-28

### Fixed & Improved
- **Unmistakable Active-Pane Focus Chrome (`[BINDER]` / `[PAPYRUS]` / `[REF]`):**
  - Replaced unreliable `:focus-within` CSS with explicit `DescendantFocus`/`DescendantBlur`-driven `.pane-active` classes so switching between Binder (`Ctrl-Q B`/`F2`), Papyrus (`Ctrl-Q E`/`F3`/`Esc`), and Reference Split (`Ctrl-Q V`/`F4`) immediately inverts the active pane's header (`● BINDER` / `● REF`), thickens its divider border (`heavy`), and flips the focused Binder tree cursor (`#binder-tree:focus > .tree--cursor`) to high-contrast inverted ink across all 6 themes.
  - Added a live `[BINDER]` / `[PAPYRUS]` / `[REF]` focus badge right in the top `ROCIN` status bar.

## [0.4.9] — 2026-11-28

### Added
- **Create Note Directly from Unresolved `[[WikiLinks]]`:**
  - Press **`Ctrl-Q L`** on any unresolved link (e.g. `[[Vespera Station]]`) to immediately launch `New Note` pre-filled with `"Vespera Station"` and focus straight on **Papyrus Type** — pick a type and press `Enter` to create and open it directly in the Reference Split without losing your place in Papyrus!
  - Inside **`Ctrl-K L`** (`Links & Backlinks`), highlight any unresolved `[[link]]` and press **`Enter`** to create & open in Papyrus or **`R`** to create & open in Reference Split.

### Fixed
- **Papyrus Header Strip tools line wrapping:** Switched `#papyrus-hud-tools` to `height: auto` with compact spacing so `^O Y Hide` never clips when all three panes (Binder, Papyrus, Reference Split) are open simultaneously.

## [0.4.8] — 2026-11-28

### Added
- **Wiki-Link Following (`Ctrl-Q L`) & Bidirectional Backlinks (`Ctrl-K L`):** Added `rocin.core.links` supporting `[[Target]]` and `[[Target|Alias]]` parsing, cursor-aware link resolution, outgoing link discovery (body `[[links]]` + schema YAML `link` fields), and incoming backlink indexing across prose and YAML frontmatter.
- **Non-disruptive `Ctrl-Q L` Follow Link:** Put your cursor on `[[Ramdeck]]` (or anywhere on that line) and press `Ctrl-Q L` to open `Ramdeck` straight into the right-hand Reference Split without losing your place in Papyrus (or open the Links & Backlinks modal if no link is on the current line).
- **Links & Backlinks Modal (`Ctrl-K L`):** Inspect every outgoing link and incoming backlink with context snippets; press `Enter` to jump in Papyrus or `R` to open in Reference Split.
- **Live Backlink Counter in Papyrus Header Strip:** Automatically displays `^K L Links (N)` in the Papyrus Header Strip tools bar when other notes reference the active document.

## [0.4.7] — 2026-11-28

### Added
- **Papyrus Window Presets at Document Creation (`Ctrl-K N`):** Added a `Papyrus Window` selector to `NewNoteModal` (with Fish-shell `→` autocomplete, `↑`/`↓` cycling, and live preset descriptions): `default`, `scene-command`, `revision-desk`, `research-hub` (World & Lore lookup → Reference Split + `[[Wiki Link]]` inserter), and `custom` (launches the Window Builder right after note creation).
- **Interactive Papyrus Window Builder (`[C] Customize Window` inside `Ctrl-O P`):** Visually frame or customize any note's frontmatter `papyrus:` window — Title, Widgets, Pinned Header Strip fields, embedded Dataview table (with live `parse_query()` syntax validation and `open_reference` / `open_main` / `insert_link` row actions), and Quick Action presets — writing clean, hand-editable YAML directly into the note's frontmatter.
- **Multiple Switchable Frontmatter Windows (`papyrus.windows:`):** Notes can define multiple named pop-up windows in frontmatter and switch between them live inside `Ctrl-O P` with `[` and `]`.
- **Inline frontmatter widget support in Papyrus Header Strip:** `format_papyrus_hud_fields()` now resolves inline widget dicts (such as `revision_passes` progress meters) defined inside a note's `papyrus:` frontmatter block.

## [0.4.6] — 2026-11-28

### Improved
- **Live table preview inside Papyrus Deck:** `run_dataview_query()` now substitutes the in-memory `context_note` when matching the active note's path, so stepping YAML widgets inside `Ctrl-O P` (Papyrus Deck) updates the embedded Dataview table row in real time before saving.
- **Themed modal list & table scrollbars:** Applied matched `scrollbar-color` styling directly on `ListView` and `DataTable` across all 6 Rocin themes so modal scrollbars blend seamlessly with each palette.

## [0.4.5] — 2026-11-28

### Added
- **Live Papyrus YAML Header Strip (`Ctrl-O Y`):** A collapsible, themed 2-line YAML strip pinned cleanly above the prose inside the Papyrus column displaying live-updating YAML widgets (including real-time word-goal progress bars as you type) and quick YAML tool shortcuts (`^K Y Properties`, `^O P Papyrus Deck`, `^Q D Dataview`, `^O Y Hide Strip`). Auto-hides on Scratchpad and in Zen Mode (`Ctrl-O Z`), persists via `show_papyrus_hud` in `config.yaml`, and supports custom pinning via `papyrus.pinned: [...]`.
- **Value/Meter Progress Widgets (`mode: value`):** `progress` schema widgets now support both `mode: words` (live word count vs goal, default) and `mode: value` (numeric progress meters like Draft Completion `%` or Revision Passes `2/3 passes` with custom `max`, `step`, and `unit`), including clamping and `scribe schemas validate` range checks.
- **Themed modal scrollbars:** Added warm `scrollbar-color` styling to `ModalScreen.theme-paper` and `ModalScreen.theme-sepia-night` so modal list scrollbars blend seamlessly with the palette.

## [0.4.4] — 2026-11-28

### Fixed
- **Custom Papyrus Type Deck widgets:** Support string field-name shorthands (`widgets: [status, ...]`) in `papyrus:` Deck YAML configs (resolving each name against the note's schema) so custom Papyrus Types created via `Ctrl-N` display their full editable `PROPERTIES` widget panel at the top of `Ctrl-O P`.
- **Snapshot `label_tag` in Papyrus Deck actions:** Read `snapshot_label` / `label_tag` parameters when running `snapshot` actions from a Deck.
- **Properties Modal highlight after `[A] Add key`:** Append newly added YAML field rows in-place instead of calling async `ListView.clear()`, so the selection bar lands cleanly on the newly added field instead of jumping to row 0.
- **Modal field label wrapping:** Switched `.field-label` to `height: auto` and tightened `NewNoteModal` / `CompileModal` labels so long hints never clip on the right edge.

## [0.4.3] — 2026-11-28

### Added
- **Fish-shell Ghost Autocomplete + Live Type Strip (`NewNoteModal`):** Added Textual `SuggestFromList` ghost-text autocomplete to the Papyrus Type input (`→` accepts completion while `Tab`/`Shift-Tab` remain 100% dedicated to field navigation), paired with a live-filtered `Types:` chip strip and `↑`/`↓` cycling directly below the box.
- **In-app Custom Papyrus Type Creator (`Ctrl-N` in `NewNoteModal` / `Workspace.create_papyrus_type()`):** Create custom Papyrus types (e.g. `location`, `faction`, `lore`) on the fly — pre-filling any unknown name you typed, prompting for optional starter YAML fields and `project`/`global` scope, and automatically generating both `templates/<type>.md` and a matching `schemas/<type>.yaml` (complete with `Ctrl-K Y` widgets and a ready-to-use `Ctrl-O P` Papyrus Deck).
- **Theme polish for ghost suggestions & type strip:** Styled `Input > .input--suggestion` and `.type-strip` across all 6 Rocin themes and enabled `→` ghost autocomplete on `CompileModal`'s format input.

## [0.4.2] — 2026-11-28

### Improved
- **Persistent field labels above every modal input:** Added `.field-label` helper labels above every text box in `NewNoteModal`, `QuickOpenModal`, `CompileModal`, `ProjectModal`, `DataviewModal`, and `PromptModal` so fields stay clearly identified even after you start typing.
- **Inline Papyrus type validation, fuzzy typo suggestions, and `↑`/`↓` cycling (`NewNoteModal`):** Misspelling a template (e.g. `charachter`) now keeps the modal open with your title, tags, and YAML intact, focuses the template field, and suggests the closest match (`did you mean 'character'?`) inline—press `↑`/`↓` to accept the suggestion or cycle through all available templates while still supporting freehand entry.
- **Compile format cycling (`CompileModal`):** Press `↑`/`↓` on the format field to cycle between available output formats (`markdown`, `html`, and installed `pdf`/`docx`/`epub` backends).

### Fixed
- **Quick Open & Snapshot list highlight sync:** Awaited `ListView.clear()` before appending filtered results so the top matched row stays visibly highlighted immediately as you type, and strengthened unfocused list-selection contrast on the `paper` theme.

## [0.4.1] — 2026-11-28

### Fixed
- **Papyrus Deck batch snapshot ordering:** Flush pending `set_field` YAML edits to disk before a `snapshot` step runs inside a `batch` action so snapshots capture the updated metadata.
- **Papyrus editor reload after non-closing Deck actions:** Track `_any_persisted` on `PapyrusDeckModal` so pressing `Esc` after a non-closing YAML-mutating action reloads Papyrus immediately without stale `mtime_ns`.
- **Papyrus Deck `run_query` callback:** Reuse `_open_dataview_modal()` when a Deck action launches Dataview so selecting rows or inline-editing YAML works identically to `Ctrl-Q D`.
- **In-place widget row updates:** Update existing `ListView` labels in-place inside `PropertiesModal` and `PapyrusDeckModal` when stepping widgets with `←`/`→`/`Space` (zero flicker or scroll jump).
- **Deck hotkey & save guards:** Require exact single-character match for `1`–`9` hotkeys and surface offline/iCloud save errors cleanly in `#deck-status`.

## [0.4.0] — 2026-11-28

### Added
- **Papyrus Pop-up Windows (`rocin.core.papyrus` & `Ctrl-O P`):** YAML-framed interactive pop-up decks over the Papyrus editor combining live editable YAML widgets, selectable embedded Dataview tables (with `open_main`, `open_reference`, or `insert_link` row actions), and 1-keystroke declarative actions (`1`–`9`) from a strict security allowlist (`set_field`, `cycle_field`, `snapshot`, `open_reference`, `open_main`, `insert_snippet`, `insert_link`, `run_query`, `toggle_view`, bounded `batch`). Configurable per-note via frontmatter `papyrus:`, per-kind in `schemas/<kind>.yaml`, or ready immediately with built-in Scene/Character Decks.
- **Dataview Query Engine (`rocin.core.dataview`):** Safe declarative `TABLE` / `LIST` query language (no `eval`) supporting `FROM`, `WHERE` (`=`, `!=`, `>`, `>=`, `<`, `<=`, `CONTAINS`, `!CONTAINS`, `EXISTS`, `!EXISTS`, `AND`, `OR`, `NOT`, parentheses), multi-column `SORT`, `LIMIT`, `AS` column aliases, built-in virtual fields (`title`, `kind`, `word_count`, `mtime`, `tags`, `file`, `path`), arbitrary nested YAML frontmatter fields, `{{this.<field>}}` context substitution, and ```` ```dataview ```` fenced block extraction.
- **`scribe query` CLI command:** Run ad-hoc Dataview queries (`scribe -p <proj> query 'TABLE ...'`), execute embedded ```` ```dataview ```` blocks in a note (`--from-note`), or emit JSON (`--json`).
- **Interactive Rocin Dataview Table (`Ctrl-Q D`):** Themed `DataTable` dashboard across all 6 themes with presets (`1`–`4`, plus `0` for active note's ```` ```dataview ```` block), live query bar (`/`), row-jump to Papyrus (`Enter`) or right-hand Reference Split (`R`), and inline YAML field editing (`E`) with atomic saves.
- **Declarative YAML UI Schemas (`rocin.core.schemas` & `scribe schemas`):** Per-kind widget schemas (`schemas/<kind>.yaml` global + per-project overrides, with sensible built-ins for `scene`, `entry`, `character`, `timeline`) supporting `select`, `link` (live entity autocomplete), `progress` (live word-goal bar), `rating` (stars), `toggle`, `number`, `list`, and `text` widgets, plus `scribe schemas list/new/edit/validate`.
- **Interactive YAML Properties UI (`Ctrl-K Y`):** Keyboard-first modal for editing the active note's frontmatter with `←`/`→`/`Space` widget stepping, `Enter` direct edit, `A` add custom YAML key, `D` clear field, and atomic save back to Papyrus.

## [0.3.0] — 2026-11-27

### Security
- **Binder path confinement:** Strictly validate `binder.yaml` node paths inside `workspace.base_dir`, rejecting absolute paths, `..` traversal, and symlinks across load, rename, and compile.
- **Project name validation:** Enforce strict `[a-z0-9][a-z0-9_-]*` validation in `Workspace` and `get_workspace()` so `-p` / `rocin <project>` cannot traverse outside `projects/`.
- **Cross-project & symlink isolation:** Narrowed `ensure_inside_workspace()` to the active project (plus global `templates/` when allowed) and refused symlink writes, trashes, snapshots, restores, and `brctl download` calls.
- **Compiler output hardening:** Added CSS string escaping for `@page` running headers (preventing `</style>`/CSS breakouts), full Typst string/markup escaping (`\`, `#`, `<`, `>`, `@`, `$`), `typst compile --root` sandboxing, and `pandoc --sandbox`.
- **Parser & config safety:** Added maximum nesting depth (`32`) to `BinderNode.from_dict()` and clamped `help_level` loaded from `config.yaml`.
- Added adversarial regression suite in `tests/test_security.py`.

### Added
- **Multi-device / external-edit (`mtime_ns`) conflict guard:** Clean buffers auto-reload external disk updates preserving cursor position; dirty buffers refuse to silently overwrite external edits, snapshot the disk version to `.snapshots/` (`external-conflict`), and flag `!CONFLICT`.
- **Live manuscript Draft word count:** Status bar displays `<scene>w / <total Draft>w` (with cached counts for non-active scenes so typing stays instant).
- **Binder nesting & safe archiving:** Added `Ctrl-K M` (`MoveToFolderModal`) to move Draft items into/out of Chapter folders and `Ctrl-K X` (`ConfirmModal`) to archive notes safely to `.trash/` (or remove a folder while promoting its children).
- **Classic WordStar Find Next (`Ctrl-L`):** Steps through subsequent matches of the active `Ctrl-Q F` search.
- **Day/Night low-fatigue themes:** Added `paper` (warm aged paperback `#EAE2CC` + charcoal ink `#2A2621`, inspired by `vim-paper`, now default) and `sepia-night` (low-blue dark umber `#1E1B17` + warm oatmeal `#D8CEBC`), plus matched `TextAreaTheme` definitions and full modal theming across all 6 themes.
- **Direct pane focus shortcuts:** Added `Ctrl-Q B` / `F2` (Binder), `Ctrl-Q E` / `F3` / `Esc` (Editor), `Ctrl-Q V` / `F4` (Reference Split), auto-focus on Binder/Reference toggle, and inverted active-pane header highlights.
- **macOS `.icloud` evicted stub protection:** Dedicated `rocin.core.icloud` helper preserves evicted scenes in `binder.yaml`, displays `☁` / `[iCloud]` indicators, avoids clobbering offloaded files on init/append, triggers `brctl download` on open, and blocks partial compiles if scenes remain offline.
- **Initial Rocin TUI & Unified Scribe Core:** Built the `~/rocin` Python package (`Textual` + `PyYAML`, installed via `pipx`), multi-project layout under iCloud `Scribe/projects/<name>/`, extensible round-trip YAML frontmatter with `--set` / `--where`, dynamic templates (`scribe templates`), plain-file snapshots, Markdown/SMF HTML/Typst/Pandoc compiler, and `rocin(1)` / `scribe(1)` manpages.

### Fixed
- **Persistent Binder renames (`Ctrl-K R`):** Renaming a note now updates its YAML frontmatter `title`/`name` (and matching `# Heading`) on disk so renames persist across reloads.
- **Synchronous dirty tracking:** Replaced async `_loading` flag with baseline-text comparison so freshly opened files never spuriously show `*MOD` and undoing back to saved state clears `*MOD`.
- **WordStar Help Level 2 rendering:** Disabled Rich markup parsing (`markup=False`) on TUI chrome bars, modals, and Binder labels so `[S]ave` / `[B]inder` brackets display verbatim.
- **Modal ergonomics:** Forwarded `↑`/`↓` from `QuickOpenModal` search input to the results list, switched `NewNoteModal` YAML parsing to `shlex.split` for quoted values, and positioned the cursor on the prose line below `# Title` when creating new notes.
- **Binder tree selection persistence:** Preserved the highlighted node across tree rebuilds when reordering (`Ctrl-K U`/`J`), renaming, or moving items.
- **Textual `Ctrl-Q` / `Ctrl-P` interception:** Disabled Textual's built-in Command Palette and overrode `Ctrl-Q` quit so all WordStar `^K`/`^Q`/`^O`/`^P` chords work consistently.
