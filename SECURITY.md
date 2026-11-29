# Security Policy

## Supported Versions

Rocin is currently in active pre-1.0 development. Security fixes are applied to the latest release on the `main` branch and distributed via the official Homebrew tap.

| Version | Supported          |
| ------- | ------------------ |
| 0.x.x (Latest) | :white_check_mark: |
| < 0.1.0 | :x:                |

---

## Security Architecture & Threat Model

Rocin is designed as a **local-first, offline-capable terminal word processor**. Because writers store unpublished manuscripts, notes, and personal research in Rocin, its security posture prioritizes local filesystem integrity and strict network isolation:

* **Zero Network Calls & Zero Telemetry:** Rocin makes no outbound HTTP/HTTPS requests, collects no usage analytics, and requires no user accounts or API keys.
* **Hardcoded Storage Boundary:** Syncing relies exclusively on the OS-managed local iCloud Drive path (`~/Library/Mobile Documents/com~apple~CloudDocs`) rather than user-configurable remote endpoints or custom cloud credentials.
* **Plain-Text & Safe Parsing:** All manuscripts, binders, and metadata are stored as local Markdown (`.md`) and YAML files. Configuration and frontmatter parsing strictly avoids unsafe deserialization or arbitrary code execution.
* **No External Plugin Execution:** Themes, layouts, and schemas are declarative (YAML/CSS) and do not execute third-party scripts.

### Out of Scope
Because Rocin operates entirely on local files without a network daemon, the following fall outside Rocin's threat boundary and rely on host OS protections:
* Physical access to an unlocked macOS session or unencrypted disk (use **FileVault**).
* Apple ID / iCloud account compromise (use **2FA** and **Advanced Data Protection**).
* Malicious modifications made directly to `.md` or `.yaml` files by other local processes running under the same user account.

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
