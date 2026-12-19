"""WordStar 4.0-inspired chord definitions and toggleable Help Level ribbons."""

from __future__ import annotations

CHORD_PREFIXES = {
    "ctrl+k": "^K",
    "ctrl+q": "^Q",
    "ctrl+o": "^O",
    "ctrl+p": "^P",
}

CHORD_TABLES: dict[str, list[tuple[str, str, str]]] = {
    "ctrl+k": [
        ("s", "Save", "save_active"),
        ("d", "Save & Quit", "save_and_quit"),
        ("q", "Quit", "quit_app"),
        ("n", "New Note/Scene", "new_note"),
        ("f", "New Chapter", "new_folder"),
        ("r", "Rename Node", "rename_node"),
        ("m", "Move to Folder", "move_to_folder"),
        ("u", "Move Up", "move_up"),
        ("j", "Move Down", "move_down"),
        ("x", "Trash/Remove", "trash_node"),
        ("t", "Trash / Restore", "trash_dialog"),
        ("b", "Snapshot Scene", "create_snapshot"),
        ("h", "Snapshot History", "snapshot_history"),
        ("y", "YAML Properties", "properties_dialog"),
        ("l", "Links & Backlinks", "links_dialog"),
        ("c", "Compile", "compile_dialog"),
        ("p", "Switch Project", "project_dialog"),
    ],
    "ctrl+q": [
        ("b", "Focus Binder", "focus_binder"),
        ("e", "Focus Editor", "focus_editor"),
        ("v", "Focus Ref Pane", "focus_reference"),
        ("d", "Ledger Table", "dataview_dialog"),
        ("o", "Outliner", "outliner_dialog"),
        ("l", "Follow [[Link]]", "follow_link"),
        ("f", "Find in Scene", "find_in_scene"),
        ("a", "Project Replace", "project_replace"),
        ("g", "Search / Filter", "quick_open"),
        ("p", "Quick Open", "quick_open"),
        ("r", "Top of Scene", "jump_top"),
        ("c", "End of Scene", "jump_bottom"),
        ("s", "Quick Scratch", "quick_scratch"),
        ("k", "Open in Ref Pane", "open_in_reference"),
    ],
    "ctrl+o": [
        ("p", "Papyrus Deck", "papyrus_deck"),
        ("y", "Toggle YAML Strip", "toggle_papyrus_hud"),
        ("b", "Toggle Binder", "toggle_binder"),
        ("r", "Toggle Ref Split", "toggle_reference"),
        ("m", "Markdown Preview", "toggle_preview"),
        ("f", "Toggle Raw YAML", "toggle_frontmatter"),
        ("w", "Typewriter Scroll", "toggle_typewriter"),
        ("t", "Cycle Theme", "cycle_theme"),
        ("z", "Zen Mode", "toggle_zen"),
    ],
    "ctrl+p": [
        ("b", "**Bold**", "format_bold"),
        ("s", "*Italic*", "format_italic"),
        ("h", "Cycle Heading", "format_heading"),
        ("q", "Blockquote", "format_quote"),
        ("d", "Scene Break", "format_scene_break"),
    ],
}

CHORD_ACTION_MAP: dict[tuple[str, str], str] = {
    (prefix, key): action
    for prefix, entries in CHORD_TABLES.items()
    for key, _, action in entries
}


def render_help_ribbon(help_level: int, pending_prefix: str | None = None) -> str:
    """Render WordStar-style help ribbon for levels 0, 1, or 2."""
    if pending_prefix and pending_prefix in CHORD_TABLES:
        label = CHORD_PREFIXES[pending_prefix]
        items = "   ".join(
            f"[{key.upper()}] {desc}" for key, desc, _ in CHORD_TABLES[pending_prefix]
        )
        return f" {label} MENU:  {items}   [ESC] Cancel"

    if help_level <= 0:
        return ""
    if help_level == 1:
        return (
            " ^K File/Binder/Snap   ^Q Focus(B/E/V)/Jump   ^O Layout/Theme   "
            "^P Format   ^J/F1 Help"
        )

    # Help level 2: classic multi-row WordStar command summary
    rows = [
        " ^K BLOCK/FILE: [S]ave [D]Save+Quit [N]ew [F]older [R]ename [M]ove [U/J]Order [X]Trash [T]rashBin [Y]AML [L]inks [B]Snap [H]ist [C]omp [P]roj",
        " ^Q QUICK/NAV:  [B]inder [E]ditor [V]Ref [D]Ledger [O]utliner [L]ink [P]Open [F]ind [A]Replace [S]cratch [K]RefOpen [R]Top [C]End",
        " ^O LAYOUT:     [P]apyrusDeck [Y]AMLStrip [B]inder [R]efSplit [M]Preview [F]rontmatter [W]Typewriter [T]heme [Z]en | ^P: [B]old [S]Ital [H]dr [Q]uote [D]Brk",
    ]
    return "\n".join(rows)
