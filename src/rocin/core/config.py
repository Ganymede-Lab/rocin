"""Workspace root discovery, machine-local storage settings, and config.yaml persistence."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import yaml

from rocin.core.frontmatter import safe_load_yaml
from rocin.core.icloud import ICLOUD_DOCS_ROOT, is_icloud_evicted, materialize_icloud_file
from rocin.core.io_utils import atomic_write_text, file_lock, friendly_display_path

ICLOUD_DOCS_DIR = ICLOUD_DOCS_ROOT
DEFAULT_ROOT_DIR = ICLOUD_DOCS_DIR / "Scribe"
LOCAL_FALLBACK_ROOT_DIR = Path.home() / "Rocin"
LOCAL_SETTINGS_PATH = Path.home() / ".config" / "rocin" / "settings.yaml"
STORAGE_MODES = ("auto", "icloud", "local", "custom")

_INITIAL_ROOT_DEFAULTS: dict[str, Path] = {
    "ICLOUD_DOCS_DIR": ICLOUD_DOCS_DIR,
    "DEFAULT_ROOT_DIR": DEFAULT_ROOT_DIR,
    "LOCAL_FALLBACK_ROOT_DIR": LOCAL_FALLBACK_ROOT_DIR,
}

DEFAULT_CONFIG: dict[str, Any] = {
    "active_project": None,
    "active_external_dir": None,
    "linked_projects": [],
    "theme": "paper",
    "help_level": 1,
    "column_width": 78,
    "typewriter_scroll": False,
    "show_frontmatter": False,
    "show_papyrus_hud": True,
    "show_binder": True,
    "show_reference": False,
    "trash_retention_days": 0,
    "session_word_goal": 0,
    "onboarded": False,
}


def _resolve_root_constant(name: str) -> Path:
    """Resolve root path constants while honoring test patches on either config or workspace."""
    current = globals()[name]
    original = _INITIAL_ROOT_DEFAULTS[name]
    if current != original:
        return current
    ws_mod = sys.modules.get("rocin.core.workspace")
    if ws_mod is not None:
        ws_val = getattr(ws_mod, name, None)
        if isinstance(ws_val, Path) and ws_val != original:
            return ws_val
    return current


def get_settings_path() -> Path:
    env_settings = os.environ.get("ROCIN_SETTINGS_FILE")
    if env_settings:
        return Path(env_settings).expanduser()
    return LOCAL_SETTINGS_PATH


def load_local_settings() -> dict[str, Any]:
    """Load machine-local storage preferences from ~/.config/rocin/settings.yaml."""
    settings: dict[str, Any] = {"storage_mode": "auto", "custom_root": None}
    path = get_settings_path()
    if path.is_symlink() or not path.exists():
        return settings
    try:
        loaded = safe_load_yaml(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, yaml.YAMLError, ValueError, TypeError, RecursionError):
        return settings
    if isinstance(loaded, dict):
        mode = str(loaded.get("storage_mode") or "auto").strip().lower()
        if mode in STORAGE_MODES:
            settings["storage_mode"] = mode
        custom = loaded.get("custom_root")
        if isinstance(custom, str) and custom.strip():
            settings["custom_root"] = custom.strip()
    return settings


def save_local_settings(settings: dict[str, Any]) -> Path:
    """Persist machine-local storage preferences safely to ~/.config/rocin/settings.yaml."""
    path = get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "storage_mode": str(settings.get("storage_mode") or "auto").strip().lower(),
        "custom_root": settings.get("custom_root") or None,
    }
    dumped = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    atomic_write_text(path, dumped)
    return path


def set_storage_root(mode: str, custom_path: str | Path | None = None) -> Path:
    """Configure default workspace storage mode ('auto', 'icloud', 'local', or 'custom')."""
    clean_mode = mode.strip().lower()
    if clean_mode not in STORAGE_MODES:
        raise ValueError(f"Invalid storage mode '{mode}'. Choose from: {', '.join(STORAGE_MODES)}.")
    custom_str: str | None = None
    if clean_mode == "custom":
        if not custom_path or not str(custom_path).strip():
            raise ValueError("Custom storage mode requires a directory path.")
        candidate = Path(str(custom_path)).expanduser()
        if candidate.is_symlink():
            raise ValueError(f"Refusing symlink as custom storage root: {candidate}")
        custom_str = str(candidate.resolve())
    save_local_settings({"storage_mode": clean_mode, "custom_root": custom_str})
    return get_root_dir()


def get_root_dir() -> Path:
    env_dir = os.environ.get("ROCIN_DIR") or os.environ.get("SCRIBE_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    default_root = _resolve_root_constant("DEFAULT_ROOT_DIR")
    local_root = _resolve_root_constant("LOCAL_FALLBACK_ROOT_DIR")
    icloud_docs = _resolve_root_constant("ICLOUD_DOCS_DIR")
    settings = load_local_settings()
    mode = settings.get("storage_mode", "auto")
    if mode == "local":
        return local_root
    if mode == "icloud":
        return default_root
    if mode == "custom" and settings.get("custom_root"):
        return Path(str(settings["custom_root"])).expanduser()
    if default_root.exists() or icloud_docs.is_dir():
        return default_root
    return local_root


def describe_storage_root(root_dir: Path | None = None) -> str:
    """Return a friendly human-readable label for the active default storage root."""
    root = (root_dir or get_root_dir()).expanduser()
    label = friendly_display_path(root)
    if os.environ.get("ROCIN_DIR") or os.environ.get("SCRIBE_DIR"):
        return f"{label} (ROCIN_DIR)"
    mode = load_local_settings().get("storage_mode", "auto")
    if mode == "local":
        return f"{label} (local)"
    if mode == "custom":
        return f"{label} (custom)"
    return label


def load_config(root_dir: Path | None = None) -> dict[str, Any]:
    root = root_dir or get_root_dir()
    cfg_path = root / "config.yaml"
    config = dict(DEFAULT_CONFIG)
    if cfg_path.is_symlink():
        return config
    if is_icloud_evicted(cfg_path) and not materialize_icloud_file(cfg_path, timeout=2.0):
        return config
    if not cfg_path.exists():
        return config
    try:
        raw = cfg_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return config
    try:
        loaded = safe_load_yaml(raw)
        if isinstance(loaded, dict):
            config.update(loaded)
    except (yaml.YAMLError, ValueError, TypeError, RecursionError):
        pass
    return config


def save_config(config: dict[str, Any], root_dir: Path | None = None) -> Path:
    root = root_dir or get_root_dir()
    root.mkdir(parents=True, exist_ok=True)
    cfg_path = root / "config.yaml"
    with file_lock(cfg_path):
        if is_icloud_evicted(cfg_path) and not materialize_icloud_file(cfg_path, timeout=2.0):
            return cfg_path
        dumped = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)
        atomic_write_text(cfg_path, dumped)
    return cfg_path


__all__ = [
    "DEFAULT_CONFIG",
    "DEFAULT_ROOT_DIR",
    "ICLOUD_DOCS_DIR",
    "LOCAL_FALLBACK_ROOT_DIR",
    "LOCAL_SETTINGS_PATH",
    "STORAGE_MODES",
    "describe_storage_root",
    "get_root_dir",
    "get_settings_path",
    "load_config",
    "load_local_settings",
    "save_config",
    "save_local_settings",
    "set_storage_root",
]
