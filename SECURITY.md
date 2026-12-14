# Security Policy

## Supported Versions

Rocin is currently in active pre-1.0 development. Security fixes are applied to the latest release on the `main` branch and distributed via the official Homebrew tap.

| Version | Supported          |
| ------- | ------------------ |
| 0.x.x (Latest) | :white_check_mark: |
| < 0.1.0 | :x:                |

---

## Security Architecture & Threat Model

Rocin is designed as a **local-first, offline-capable terminal word processor** that can open both user-managed workspaces (iCloud Drive / `~/Rocin` / custom folders) and **arbitrary local folders or cloned Git repositories** (`rocin .`, `scribe -C <path>`). Because writers store unpublished manuscripts and may also open shared or third-party repositories, Rocin's security posture prioritizes strict workspace confinement and safe declarative parsing:

* **Zero Network Calls & Zero Telemetry:** Rocin makes no outbound HTTP/HTTPS requests, collects no usage analytics, and requires no user accounts or API keys.
* **Strict Workspace & Symlink Confinement:** All note reads/writes, Draft Binder entries (`binder.yaml`), snapshots (`.snapshots/`), exports (`exports/`), templates, schemas, and Trash restores (`.trash/manifest.yaml`) are strictly confined to the active workspace, refuse both leaf symlinks and symlinked subdirectories, block hidden directories (e.g. `.git/`, `.env`) and non-`.md` targets in Binder/Trash restore, and strip executable permission bits on restored files.
* **Untrusted Cloned-Repo Safety:** Opening a cloned Git repository does not execute hooks, scripts, or shell commands. Read-only `scribe` CLI commands (`list`, `find`, `query`, `schemas list/validate`, `templates list`, `snapshots`, `trash list`) do not write to the workspace, automatic `trash_retention_days` purging is skipped on external Git repos, and `detect_cwd_project()` refuses world-writable sticky directories (`/tmp`) or directories owned by another user.
* **Plain-Text & Bounded Safe Parsing:** YAML parsing rejects aliases/anchors (mitigating YAML "billion laughs" bombs), caps node count, byte size, and nesting depth, guards non-finite floats (`.inf`/`NaN`), and uses strictly linear-time regexes for Ledger headings and `[[WikiLinks]]`.
* **No External Plugin Execution & Hardened Output:** Ledger queries and Papyrus Deck actions are strictly declarative (zero `eval()`, zero `shell=True`, allowlisted actions with bounded non-recursive batches). Built-in HTML/CSS/Typst compilation escapes prose/metadata, Pandoc runs with `--sandbox -f markdown-raw_html-raw_tex-yaml_metadata_block` and timeouts, TUI `DataTable`/labels disable Rich markup parsing, and `scribe` CLI output strips ANSI/OSC terminal escape sequences.

### Out of Scope
Because Rocin operates entirely on local files without a network daemon, the following fall outside Rocin's threat boundary and rely on host OS protections:
* Physical access to an unlocked OS session or unencrypted disk (use **FileVault** / full-disk encryption).
* Apple ID / iCloud account compromise (use **2FA** and **Advanced Data Protection**).
* Malicious local code already executing under the same user account outside Rocin.

---

## Reporting a Vulnerability

If you discover a security vulnerability—such as a path traversal flaw in binder/file resolution, unsafe YAML/Markdown parsing, shell injection in file-opening commands, or unintended file deletion/overwrite behavior—please **do not open a public GitHub issue**.

Instead, report it privately using one of the following methods:

1. **GitHub Private Vulnerability Reporting (Preferred):** Navigate to the **Security** tab of the [ganymede-lab/rocin](https://github.com/ganymede-lab/rocin) repository and click **"Report a vulnerability"**.
2. **Direct Maintainer Contact:** Reach out via the contact details listed on the [Rocin project page](https://ganymede-lab.github.io/rocin/).

### What to Include
* A clear description of the vulnerability and potential impact (e.g., arbitrary file write outside the project binder).
* Step-by-step reproduction instructions or a minimal proof-of-concept Markdown/YAML file.
* Your environment details (macOS version, terminal emulator, and `rocin --version`).

### Response Timeline
* **Acknowledgment:** Within **72 hours** of report receipt.
* **Triage & Fix:** Confirmed vulnerabilities affecting local file safety or parser execution are prioritized for the next patch release, with credit given in the release notes unless you prefer to remain anonymous.
