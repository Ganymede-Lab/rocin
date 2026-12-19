"""Declarative YAML extensibility loaders (themes/*.yaml, queries.yaml, schemas/presets.yaml).

Strictly data-driven with zero code execution: every file is confined to the active
workspace or Rocin root, checked for symlink traversal, parsed via alias-safe
bounded `safe_load_yaml()`, and validated against strict allowlists.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from rocin.core.frontmatter import safe_load_yaml
from rocin.core.icloud import is_icloud_evicted, materialize_icloud_file
from rocin.core.workspace import (
    NAME_RE,
    Workspace,
    ensure_no_symlink_components,
    normalize_template_name,
)

# Strict CSS color allowlist (hex #RGB..#RRGGBBAA or rgb()/rgba()) to prevent CSS injection
_SAFE_COLOR_RE = re.compile(
    r"^(?:#[0-9a-fA-F]{3,8}|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}"
    r"(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\))$"
)

ALLOWED_THEME_COLOR_KEYS = frozenset(
    {
        "bg",
        "fg",
        "surface",
        "surface_alt",
        "status_bg",
        "status_fg",
        "header_bg",
        "header_fg",
        "border",
        "border_strong",
        "active_bg",
        "active_fg",
        "cursor_bg",
        "cursor_fg",
        "hover_bg",
        "hover_fg",
        "muted",
        "subtle",
        "placeholder",
        "input_bg",
        "input_fg",
        "input_border",
        "input_focus",
        "modal_bg",
        "modal_fg",
        "modal_border",
        "modal_backdrop",
        "error_fg",
        "error_bg",
        "strip_fg",
        "strip_bg",
        "scroll",
        "scroll_hover",
        "scroll_active",
        "scroll_bg",
        "row_even",
        "row_odd",
    }
)


def is_safe_color(value: Any) -> bool:
    return isinstance(value, str) and bool(_SAFE_COLOR_RE.match(value.strip()))


def _load_safe_yaml_file(path: Path, root: Path) -> Any:
    if not path.exists() or path.is_symlink():
        return None
    try:
        ensure_no_symlink_components(path, root, allow_root=False)
    except ValueError:
        return None
    if is_icloud_evicted(path) and not materialize_icloud_file(path, timeout=2.0):
        return None
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        return safe_load_yaml(raw)
    except (OSError, ValueError, TypeError, RecursionError):
        return None
    except Exception:
        return None


def _is_light_hex(color: str) -> bool:
    """Return True if a #RRGGBB or #RGB color is perceptually light."""
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) < 6:
        return False
    try:
        r = int(c[0:2], 16)
        g = int(c[2:4], 16)
        b = int(c[4:6], 16)
    except ValueError:
        return False
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return lum >= 140.0


def discover_custom_themes(workspace: Workspace) -> dict[str, dict[str, Any]]:
    """Discover declarative user themes from global themes/*.yaml and project themes/*.yaml."""
    discovered: dict[str, dict[str, Any]] = {}
    layers: list[tuple[str, Path, Path]] = [
        ("global", workspace.root_dir / "themes", workspace.root_dir)
    ]
    if workspace.is_project:
        layers.append(("project", workspace.base_dir / "themes", workspace.base_dir))

    for origin, directory, root in layers:
        if not directory.exists() or directory.is_symlink():
            continue
        try:
            ensure_no_symlink_components(directory, root, allow_root=True)
        except ValueError:
            continue
        for ext in ("*.yaml", "*.yml"):
            for path in sorted(directory.glob(ext), key=lambda p: p.name.lower()):
                if path.is_symlink() or not path.is_file():
                    continue
                slug = normalize_template_name(path.stem)
                if not slug or not NAME_RE.match(slug):
                    continue
                loaded = _load_safe_yaml_file(path, root)
                if not isinstance(loaded, dict):
                    continue

                colors: dict[str, str] = {}
                raw_colors = loaded.get("colors") if isinstance(loaded.get("colors"), dict) else loaded
                for key in ALLOWED_THEME_COLOR_KEYS:
                    val = raw_colors.get(key)
                    if is_safe_color(val):
                        colors[key] = str(val).strip()

                # Support intuitive shorthand: `accent` maps to border_strong/active_bg if omitted
                accent = raw_colors.get("accent")
                if is_safe_color(accent):
                    accent_str = str(accent).strip()
                    colors.setdefault("border_strong", accent_str)
                    colors.setdefault("input_focus", accent_str)

                if not colors:
                    continue

                base = str(loaded.get("base") or "").strip().lower()
                if not base:
                    bg = colors.get("bg", "")
                    base = "paper" if (bg.startswith("#") and _is_light_hex(bg)) else "sepia-night"

                label = str(loaded.get("label") or loaded.get("title") or slug.replace("-", " ").title()).strip()
                discovered[slug] = {
                    "name": slug,
                    "label": label,
                    "base": base,
                    "origin": origin,
                    "path": path,
                    "colors": colors,
                }
    return discovered


def discover_query_presets(
    workspace: Workspace, builtin_presets: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """Return built-in Ledger query presets layered with global & project queries.yaml."""
    ordered_labels: list[str] = [label for label, _ in builtin_presets]
    by_label: dict[str, str] = {label: query for label, query in builtin_presets}

    layers: list[tuple[Path, Path]] = [
        (workspace.root_dir / "queries.yaml", workspace.root_dir),
    ]
    if workspace.is_project:
        layers.append((workspace.base_dir / "queries.yaml", workspace.base_dir))

    for path, root in layers:
        loaded = _load_safe_yaml_file(path, root)
        if loaded is None:
            continue
        entries: list[tuple[str, str]] = []
        if isinstance(loaded, list):
            for item in loaded:
                if isinstance(item, dict):
                    lbl = str(item.get("label") or item.get("name") or item.get("title") or "").strip()
                    qry = str(item.get("query") or "").strip()
                    if lbl and qry:
                        entries.append((lbl, qry))
        elif isinstance(loaded, dict):
            raw_list = loaded.get("queries") or loaded.get("presets")
            if isinstance(raw_list, list):
                for item in raw_list:
                    if isinstance(item, dict):
                        lbl = str(item.get("label") or item.get("name") or item.get("title") or "").strip()
                        qry = str(item.get("query") or "").strip()
                        if lbl and qry:
                            entries.append((lbl, qry))
            elif isinstance(raw_list, dict):
                for lbl, qry in raw_list.items():
                    s_lbl = str(lbl).strip()
                    s_qry = str(qry).strip() if isinstance(qry, str) else ""
                    if s_lbl and s_qry:
                        entries.append((s_lbl, s_qry))
            else:
                for lbl, qry in loaded.items():
                    if isinstance(qry, str) and str(lbl).strip() and qry.strip():
                        entries.append((str(lbl).strip(), qry.strip()))

        for lbl, qry in entries:
            if lbl not in by_label:
                ordered_labels.append(lbl)
            by_label[lbl] = qry

    return [(lbl, by_label[lbl]) for lbl in ordered_labels]


def discover_papyrus_presets(workspace: Workspace) -> dict[str, dict[str, Any]]:
    """Discover custom Papyrus Deck presets from global & project schemas/presets.yaml."""
    presets: dict[str, dict[str, Any]] = {}
    layers: list[tuple[Path, Path]] = [
        (workspace.root_dir / "schemas" / "presets.yaml", workspace.root_dir),
    ]
    if workspace.is_project:
        layers.append((workspace.base_dir / "schemas" / "presets.yaml", workspace.base_dir))

    for path, root in layers:
        loaded = _load_safe_yaml_file(path, root)
        if not isinstance(loaded, dict):
            continue
        raw_presets = loaded.get("presets") if isinstance(loaded.get("presets"), dict) else loaded
        for raw_name, spec in raw_presets.items():
            key = normalize_template_name(str(raw_name))
            if not key or not NAME_RE.match(key) or not isinstance(spec, dict):
                continue
            presets[key] = dict(spec)
    return presets
