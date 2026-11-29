"""Built-in writing-friendly themes for Rocin, anchored by vim-paper."""

from __future__ import annotations

from rich.style import Style
from textual.widgets.text_area import TextAreaTheme

THEME_ORDER = [
    "paper",
    "sepia-night",
    "dark-mono",
    "amber-crt",
    "phosphor-green",
    "wordstar-blue",
]

THEME_LABELS = {
    "paper": "Paper (Warm Paperback)",
    "sepia-night": "Sepia Night (Low-Blue Dark)",
    "dark-mono": "Dark Monochrome",
    "amber-crt": "Amber CRT",
    "phosphor-green": "Phosphor Green",
    "wordstar-blue": "WordStar Classic Blue",
}

THEME_ALIASES = {
    "light-paper": "paper",
}


def resolve_theme_name(name: str | None) -> str:
    if not name:
        return THEME_ORDER[0]
    mapped = THEME_ALIASES.get(name, name)
    return mapped if mapped in THEME_ORDER else THEME_ORDER[0]


def next_theme(current: str) -> str:
    resolved = resolve_theme_name(current)
    idx = THEME_ORDER.index(resolved)
    return THEME_ORDER[(idx + 1) % len(THEME_ORDER)]


def build_editor_themes() -> list[TextAreaTheme]:
    """Create matching TextAreaTheme definitions (cursor, selection, Markdown syntax) for all themes."""
    return [
        # Daytime warm paperback: aged paper (#EAE2CC) + soft charcoal ink (#2A2621), ~10.6:1 contrast
        TextAreaTheme(
            name="rocin-paper",
            base_style=Style(color="#2a2621", bgcolor="#eae2cc"),
            gutter_style=Style(color="#8a806e", bgcolor="#eae2cc"),
            cursor_style=Style(color="#eae2cc", bgcolor="#2a2621"),
            cursor_line_style=Style(bgcolor="#e1d8c0"),
            cursor_line_gutter_style=Style(color="#575045", bgcolor="#e1d8c0", bold=True),
            bracket_matching_style=Style(bgcolor="#d4cbb3", bold=True),
            selection_style=Style(color="#2a2621", bgcolor="#d4cbb3"),
            syntax_styles={
                "heading": Style(color="#24201b", bold=True),
                "heading.marker": Style(color="#8a806e"),
                "bold": Style(color="#24201b", bold=True),
                "italic": Style(color="#423c33", italic=True),
                "strikethrough": Style(color="#8a806e", strike=True),
                "inline_code": Style(color="#2f5d24", bgcolor="#ddd4bc"),
                "info_string": Style(color="#575045"),
                "list.marker": Style(color="#7a705f", bold=True),
                "link.label": Style(color="#2b5b84", underline=True),
                "link.uri": Style(color="#6e6658"),
                "punctuation.special": Style(color="#6e6658"),
                "punctuation.delimiter": Style(color="#7a705f"),
                "punctuation.bracket": Style(color="#7a705f"),
                "comment": Style(color="#7a705f", italic=True),
                "yaml.field": Style(color="#8a3d2b", bold=True),
                "string": Style(color="#2f5d24"),
                "number": Style(color="#8a3d2b"),
                "boolean": Style(color="#2b5b84"),
            },
        ),
        # Nighttime low-blue sepia charcoal (#1E1B17) + warm oatmeal ink (#D8CEBC), ~9.7:1 contrast
        TextAreaTheme(
            name="rocin-sepia-night",
            base_style=Style(color="#d8cebc", bgcolor="#1e1b17"),
            gutter_style=Style(color="#7d7364", bgcolor="#1e1b17"),
            cursor_style=Style(color="#1e1b17", bgcolor="#d8cebc"),
            cursor_line_style=Style(bgcolor="#27231e"),
            cursor_line_gutter_style=Style(color="#b8ae9c", bgcolor="#27231e", bold=True),
            bracket_matching_style=Style(bgcolor="#3d362d", bold=True),
            selection_style=Style(color="#eae0ce", bgcolor="#3d362d"),
            syntax_styles={
                "heading": Style(color="#eae0ce", bold=True),
                "heading.marker": Style(color="#7d7364"),
                "bold": Style(color="#eae0ce", bold=True),
                "italic": Style(color="#c7bba5", italic=True),
                "strikethrough": Style(color="#7d7364", strike=True),
                "inline_code": Style(color="#c2b280", bgcolor="#2a251e"),
                "info_string": Style(color="#a59b8a"),
                "list.marker": Style(color="#968b79", bold=True),
                "link.label": Style(color="#c99d66", underline=True),
                "link.uri": Style(color="#8a7f6e"),
                "punctuation.special": Style(color="#968b79"),
                "punctuation.delimiter": Style(color="#8a7f6e"),
                "punctuation.bracket": Style(color="#8a7f6e"),
                "comment": Style(color="#8a7f6e", italic=True),
                "yaml.field": Style(color="#d4956a", bold=True),
                "string": Style(color="#c2b280"),
                "number": Style(color="#d4956a"),
                "boolean": Style(color="#c99d66"),
            },
        ),
        TextAreaTheme(
            name="rocin-dark-mono",
            base_style=Style(color="#e4e7ec", bgcolor="#15171c"),
            gutter_style=Style(color="#667085", bgcolor="#15171c"),
            cursor_style=Style(color="#15171c", bgcolor="#e4e7ec"),
            cursor_line_style=Style(bgcolor="#1e222a"),
            cursor_line_gutter_style=Style(color="#d0d5dd", bgcolor="#1e222a"),
            bracket_matching_style=Style(bgcolor="#2b303b", bold=True),
            selection_style=Style(color="#f8fafc", bgcolor="#344054"),
            syntax_styles={
                "heading": Style(color="#f8fafc", bold=True),
                "heading.marker": Style(color="#667085"),
                "bold": Style(color="#f8fafc", bold=True),
                "italic": Style(color="#cbd5e1", italic=True),
                "strikethrough": Style(color="#667085", strike=True),
                "inline_code": Style(color="#d0d5dd", bgcolor="#20242c"),
                "list.marker": Style(color="#98a2b3", bold=True),
                "link.label": Style(color="#93c5fd", underline=True),
                "link.uri": Style(color="#667085"),
                "punctuation.special": Style(color="#98a2b3"),
                "yaml.field": Style(color="#93c5fd", bold=True),
                "string": Style(color="#cbd5e1"),
            },
        ),
        TextAreaTheme(
            name="rocin-amber-crt",
            base_style=Style(color="#ffb000", bgcolor="#141008"),
            gutter_style=Style(color="#8c6200", bgcolor="#141008"),
            cursor_style=Style(color="#141008", bgcolor="#ffd166"),
            cursor_line_style=Style(bgcolor="#1f180b"),
            cursor_line_gutter_style=Style(color="#ffd166", bgcolor="#1f180b"),
            bracket_matching_style=Style(bgcolor="#33250c", bold=True),
            selection_style=Style(color="#141008", bgcolor="#cc8800"),
            syntax_styles={
                "heading": Style(color="#ffe08a", bold=True),
                "heading.marker": Style(color="#8c6200"),
                "bold": Style(color="#ffe08a", bold=True),
                "italic": Style(color="#e69f00", italic=True),
                "inline_code": Style(color="#ffd166", bgcolor="#241b0c"),
                "list.marker": Style(color="#cc8800", bold=True),
                "link.label": Style(color="#ffe08a", underline=True),
                "punctuation.special": Style(color="#cc8800"),
                "yaml.field": Style(color="#ffd166", bold=True),
            },
        ),
        TextAreaTheme(
            name="rocin-phosphor-green",
            base_style=Style(color="#33ff66", bgcolor="#07130a"),
            gutter_style=Style(color="#1c8c3a", bgcolor="#07130a"),
            cursor_style=Style(color="#07130a", bgcolor="#99ffb3"),
            cursor_line_style=Style(bgcolor="#0d2213"),
            cursor_line_gutter_style=Style(color="#99ffb3", bgcolor="#0d2213"),
            bracket_matching_style=Style(bgcolor="#163b21", bold=True),
            selection_style=Style(color="#07130a", bgcolor="#26b84b"),
            syntax_styles={
                "heading": Style(color="#b3ffc6", bold=True),
                "heading.marker": Style(color="#1c8c3a"),
                "bold": Style(color="#b3ffc6", bold=True),
                "italic": Style(color="#66ff8c", italic=True),
                "inline_code": Style(color="#99ffb3", bgcolor="#0e2615"),
                "list.marker": Style(color="#26b84b", bold=True),
                "link.label": Style(color="#b3ffc6", underline=True),
                "punctuation.special": Style(color="#26b84b"),
                "yaml.field": Style(color="#99ffb3", bold=True),
            },
        ),
        TextAreaTheme(
            name="rocin-wordstar-blue",
            base_style=Style(color="#f4f7ff", bgcolor="#000084"),
            gutter_style=Style(color="#55ffff", bgcolor="#000084"),
            cursor_style=Style(color="#000040", bgcolor="#ffff55"),
            cursor_line_style=Style(bgcolor="#00009e"),
            cursor_line_gutter_style=Style(color="#ffff55", bgcolor="#00009e"),
            bracket_matching_style=Style(bgcolor="#0055aa", bold=True),
            selection_style=Style(color="#000040", bgcolor="#00a8a8"),
            syntax_styles={
                "heading": Style(color="#ffff55", bold=True),
                "heading.marker": Style(color="#55ffff"),
                "bold": Style(color="#ffffff", bold=True),
                "italic": Style(color="#a8e6ff", italic=True),
                "inline_code": Style(color="#55ffff", bgcolor="#00005c"),
                "list.marker": Style(color="#55ffff", bold=True),
                "link.label": Style(color="#55ffff", underline=True),
                "punctuation.special": Style(color="#55ffff"),
                "yaml.field": Style(color="#ffff55", bold=True),
            },
        ),
    ]


ROCIN_CSS = """
Screen {
    layout: vertical;
}

.hidden {
    display: none;
}

#status-bar {
    height: 1;
    dock: top;
    padding: 0 1;
    text-style: bold;
}

#help-bar {
    height: auto;
    padding: 0 1;
    border-bottom: solid $accent;
}

#help-bar.hidden {
    display: none;
}

#workspace-row {
    height: 1fr;
    layout: horizontal;
}

#binder-pane {
    width: 30;
    min-width: 22;
    max-width: 44;
    border-right: solid $accent;
    padding: 0 1;
}

#binder-pane.hidden {
    display: none;
}

#binder-header {
    height: 1;
    text-style: bold;
    padding: 0 0 0 1;
}

#binder-tree {
    height: 1fr;
}

#editor-shell {
    width: 1fr;
    height: 1fr;
    align: center top;
    padding: 1 3 0 3;
}

#editor-column {
    width: 100%;
    max-width: 82;
    height: 1fr;
}

#papyrus-hud {
    height: auto;
    padding: 0 1;
    margin-bottom: 1;
    border-bottom: solid $accent;
}

#papyrus-hud.hidden {
    display: none;
}

#papyrus-hud-fields {
    height: auto;
    text-style: bold;
}

#papyrus-hud-tools {
    height: auto;
    opacity: 0.8;
}

#main-editor {
    width: 100%;
    height: 1fr;
    border: none;
}

#reference-pane {
    width: 38%;
    min-width: 28;
    border-left: solid $accent;
    layout: vertical;
}

#reference-pane.hidden {
    display: none;
}

#reference-header {
    height: 1;
    padding: 0 1;
    text-style: bold;
}

#reference-editor {
    width: 100%;
    height: 1fr;
    border: none;
}

#message-bar {
    height: 1;
    dock: bottom;
    padding: 0 1;
}

/* Modal styling */
ModalScreen {
    align: center middle;
    background: rgba(0, 0, 0, 0.55);
}

.modal-box {
    width: 74;
    max-width: 92%;
    height: auto;
    max-height: 90%;
    overflow-y: auto;
    padding: 1 2;
    border: double $accent;
}

.modal-wide {
    width: 104;
    max-width: 96%;
    height: 82%;
    max-height: 92%;
    padding: 1 2;
    border: double $accent;
}

.dv-table {
    height: 1fr;
    margin: 1 0;
}

.deck-section-label {
    text-style: bold;
    margin-top: 1;
}

.deck-widgets {
    height: 7;
    margin: 0 0 1 0;
}

.deck-table {
    height: 1fr;
    min-height: 6;
    margin: 0 0 1 0;
}

.deck-actions {
    padding: 0 1;
    text-style: bold;
}

.modal-title {
    text-style: bold;
    margin-bottom: 1;
}

.field-label {
    height: auto;
    padding: 0 0 0 1;
    margin-top: 1;
    text-style: bold;
}

.type-strip {
    height: auto;
    padding: 0 1;
    opacity: 0.9;
}

.modal-error {
    padding: 0 1;
    margin-top: 1;
    text-style: bold;
}

.modal-error.hidden {
    display: none;
}

.modal-hint {
    margin-top: 1;
    opacity: 0.85;
}

.modal-list {
    height: 14;
    margin: 1 0;
    border: solid $accent;
}

.diff-view {
    height: 14;
    margin: 1 0;
    border: solid $accent;
    overflow-y: auto;
    padding: 0 1;
}

/* ---- Theme: Paper (Daytime Warm Paperback) ---- */
Screen.theme-paper {
    background: #eae2cc;
    color: #2a2621;
    scrollbar-color: #b8ae97;
    scrollbar-color-hover: #8a806e;
    scrollbar-color-active: #575045;
    scrollbar-background: #e2dac4;
}
Screen.theme-paper #status-bar {
    background: #d4cbb3;
    color: #2a2621;
}
Screen.theme-paper #help-bar {
    background: #e2dac4;
    color: #575045;
    border-bottom: solid #c2b89f;
}
Screen.theme-paper #binder-pane {
    background: #e2dac4;
    border-right: solid #c2b89f;
}
Screen.theme-paper #binder-header,
Screen.theme-paper #reference-header {
    background: #d9d0b8;
    color: #3d372f;
}
Screen.theme-paper #binder-pane.pane-active {
    border-right: heavy #2a2621;
}
Screen.theme-paper #reference-pane.pane-active {
    border-left: heavy #2a2621;
}
Screen.theme-paper #binder-pane.pane-active #binder-header,
Screen.theme-paper #reference-pane.pane-active #reference-header {
    background: #2a2621;
    color: #eae2cc;
}
Screen.theme-paper #binder-tree {
    background: #e2dac4;
    color: #322d27;
    scrollbar-color: #b8ae97;
    scrollbar-color-hover: #8a806e;
    scrollbar-color-active: #575045;
    scrollbar-background: #dad1ba;
}
Screen.theme-paper #binder-tree > .tree--cursor {
    background: #d4cbb3;
    color: #24201b;
    text-style: bold;
}
Screen.theme-paper #binder-tree:focus > .tree--cursor {
    background: #2a2621;
    color: #eae2cc;
    text-style: bold;
}
Screen.theme-paper #binder-tree > .tree--highlight {
    background: #dcd3bc;
    color: #24201b;
}
Screen.theme-paper #binder-tree > .tree--guides {
    color: #b8ae97;
}
Screen.theme-paper #editor-shell,
Screen.theme-paper #main-editor {
    background: #eae2cc;
    color: #2a2621;
}
Screen.theme-paper #papyrus-hud {
    background: #e2dac4;
    border-bottom: solid #c2b89f;
}
Screen.theme-paper #papyrus-hud-fields {
    color: #2a2621;
}
Screen.theme-paper #papyrus-hud-tools {
    color: #6e6658;
}
Screen.theme-paper #reference-pane,
Screen.theme-paper #reference-editor {
    background: #e6dec8;
    color: #2a2621;
}
Screen.theme-paper #reference-pane {
    border-left: solid #c2b89f;
}
Screen.theme-paper #message-bar {
    background: #e2dac4;
    color: #575045;
}
Screen.theme-paper .modal-box {
    background: #eae2cc;
    color: #2a2621;
    border: double #8a806e;
}
ModalScreen.theme-paper {
    background: rgba(42, 38, 33, 0.48);
    scrollbar-color: #b8ae97;
    scrollbar-color-hover: #8a806e;
    scrollbar-color-active: #575045;
    scrollbar-background: #e2dac4;
}
Screen.theme-paper Input {
    background: #e2dac4;
    color: #2a2621;
    border: solid #b8ae97;
    background-tint: transparent;
}
Screen.theme-paper Input:focus {
    border: solid #575045;
    background-tint: transparent;
}
Screen.theme-paper Input > .input--placeholder,
Screen.theme-paper Input > .input--suggestion {
    color: #7a705f;
}
Screen.theme-paper Input > .input--cursor {
    background: #2a2621;
    color: #eae2cc;
}
Screen.theme-paper Input > .input--selection {
    background: #d4cbb3;
    color: #2a2621;
}
Screen.theme-paper ListView {
    background: #e2dac4;
    color: #2a2621;
    border: solid #b8ae97;
    background-tint: transparent;
    scrollbar-color: #b8ae97;
    scrollbar-color-hover: #8a806e;
    scrollbar-color-active: #575045;
    scrollbar-background: #dad1ba;
}
Screen.theme-paper ListView:focus {
    background-tint: transparent;
}
Screen.theme-paper ListView > ListItem {
    color: #2a2621;
    padding: 0 1;
}
Screen.theme-paper ListView > ListItem.-hovered {
    background: #dcd3bc;
    color: #24201b;
}
Screen.theme-paper ListView > ListItem.-highlight {
    background: #cfc4a8;
    color: #24201b;
    text-style: bold;
}
Screen.theme-paper .field-label {
    color: #575045;
}
Screen.theme-paper .type-strip {
    color: #423c33;
    background: #e2dac4;
}
Screen.theme-paper .modal-error {
    color: #9e2a2b;
    background: #e6d3c8;
}
Screen.theme-paper ListView:focus > ListItem.-highlight {
    background: #2a2621;
    color: #eae2cc;
    text-style: bold;
}
Screen.theme-paper .diff-view {
    background: #e2dac4;
    color: #2a2621;
    border: solid #b8ae97;
}
Screen.theme-paper .modal-wide {
    background: #eae2cc;
    color: #2a2621;
    border: double #8a806e;
}
Screen.theme-paper DataTable {
    background: #e2dac4;
    color: #2a2621;
    border: solid #b8ae97;
    scrollbar-color: #b8ae97;
    scrollbar-color-hover: #8a806e;
    scrollbar-color-active: #575045;
    scrollbar-background: #dad1ba;
}
Screen.theme-paper DataTable > .datatable--header {
    background: #d4cbb3;
    color: #24201b;
    text-style: bold;
}
Screen.theme-paper DataTable > .datatable--cursor {
    background: #2a2621;
    color: #eae2cc;
    text-style: bold;
}
Screen.theme-paper DataTable > .datatable--even-row {
    background: #e6dec8;
}
Screen.theme-paper DataTable > .datatable--odd-row {
    background: #e2dac4;
}

/* ---- Theme: Sepia Night (Nighttime Low-Blue Dark) ---- */
Screen.theme-sepia-night {
    background: #1e1b17;
    color: #d8cebc;
    scrollbar-color: #4a4237;
    scrollbar-color-hover: #7d7364;
    scrollbar-color-active: #a59b8a;
    scrollbar-background: #231f1a;
}
ModalScreen.theme-sepia-night {
    background: rgba(10, 9, 7, 0.65);
    scrollbar-color: #4a4237;
    scrollbar-color-hover: #7d7364;
    scrollbar-color-active: #a59b8a;
    scrollbar-background: #231f1a;
}
Screen.theme-sepia-night #status-bar {
    background: #2c2721;
    color: #e2d9c8;
}
Screen.theme-sepia-night #help-bar {
    background: #231f1a;
    color: #a59b8a;
    border-bottom: solid #3a332a;
}
Screen.theme-sepia-night #binder-pane {
    background: #231f1a;
    border-right: solid #3a332a;
}
Screen.theme-sepia-night #binder-header,
Screen.theme-sepia-night #reference-header {
    background: #2a251e;
    color: #c7bba5;
}
Screen.theme-sepia-night #binder-pane.pane-active {
    border-right: heavy #d8cebc;
}
Screen.theme-sepia-night #reference-pane.pane-active {
    border-left: heavy #d8cebc;
}
Screen.theme-sepia-night #binder-pane.pane-active #binder-header,
Screen.theme-sepia-night #reference-pane.pane-active #reference-header {
    background: #d8cebc;
    color: #1e1b17;
}
Screen.theme-sepia-night #binder-tree {
    background: #231f1a;
    color: #cfc4b0;
}
Screen.theme-sepia-night #binder-tree > .tree--cursor {
    background: #363027;
    color: #eae0ce;
    text-style: bold;
}
Screen.theme-sepia-night #binder-tree:focus > .tree--cursor {
    background: #d8cebc;
    color: #1e1b17;
    text-style: bold;
}
Screen.theme-sepia-night #binder-tree > .tree--highlight {
    background: #2d2821;
    color: #eae0ce;
}
Screen.theme-sepia-night #binder-tree > .tree--guides {
    color: #4a4237;
}
Screen.theme-sepia-night #editor-shell,
Screen.theme-sepia-night #main-editor {
    background: #1e1b17;
    color: #d8cebc;
}
Screen.theme-sepia-night #papyrus-hud {
    background: #25211b;
    border-bottom: solid #3a332a;
}
Screen.theme-sepia-night #papyrus-hud-fields {
    color: #e2d9c8;
}
Screen.theme-sepia-night #papyrus-hud-tools {
    color: #968b79;
}
Screen.theme-sepia-night #reference-pane,
Screen.theme-sepia-night #reference-editor {
    background: #211d18;
    color: #d8cebc;
}
Screen.theme-sepia-night #reference-pane {
    border-left: solid #3a332a;
}
Screen.theme-sepia-night #message-bar {
    background: #231f1a;
    color: #a59b8a;
}
Screen.theme-sepia-night .modal-box {
    background: #231f1a;
    color: #d8cebc;
    border: double #7d7364;
}
Screen.theme-sepia-night Input {
    background: #1e1b17;
    color: #e2d9c8;
    border: solid #4a4237;
    background-tint: transparent;
}
Screen.theme-sepia-night Input:focus {
    border: solid #a59b8a;
    background-tint: transparent;
}
Screen.theme-sepia-night Input > .input--placeholder,
Screen.theme-sepia-night Input > .input--suggestion {
    color: #7d7364;
}
Screen.theme-sepia-night Input > .input--cursor {
    background: #d8cebc;
    color: #1e1b17;
}
Screen.theme-sepia-night ListView {
    background: #1e1b17;
    color: #d8cebc;
    border: solid #3a332a;
    background-tint: transparent;
    scrollbar-color: #4a4237;
    scrollbar-color-hover: #7d7364;
    scrollbar-color-active: #a59b8a;
    scrollbar-background: #231f1a;
}
Screen.theme-sepia-night ListView:focus {
    background-tint: transparent;
}
Screen.theme-sepia-night ListView > ListItem {
    color: #d8cebc;
    padding: 0 1;
}
Screen.theme-sepia-night ListView > ListItem.-hovered {
    background: #2d2821;
    color: #eae0ce;
}
Screen.theme-sepia-night ListView > ListItem.-highlight {
    background: #363027;
    color: #eae0ce;
    text-style: bold;
}
Screen.theme-sepia-night ListView:focus > ListItem.-highlight {
    background: #d8cebc;
    color: #1e1b17;
    text-style: bold;
}
Screen.theme-sepia-night .diff-view {
    background: #1e1b17;
    color: #d8cebc;
    border: solid #3a332a;
}
Screen.theme-sepia-night .modal-wide {
    background: #231f1a;
    color: #d8cebc;
    border: double #7d7364;
}
Screen.theme-sepia-night DataTable {
    background: #1e1b17;
    color: #d8cebc;
    border: solid #3a332a;
    scrollbar-color: #4a4237;
    scrollbar-color-hover: #7d7364;
    scrollbar-color-active: #a59b8a;
    scrollbar-background: #231f1a;
}
Screen.theme-sepia-night DataTable > .datatable--header {
    background: #2c2721;
    color: #eae0ce;
    text-style: bold;
}
Screen.theme-sepia-night DataTable > .datatable--cursor {
    background: #d8cebc;
    color: #1e1b17;
    text-style: bold;
}
Screen.theme-sepia-night DataTable > .datatable--even-row {
    background: #221e19;
}
Screen.theme-sepia-night .field-label {
    color: #b8ae9c;
}
Screen.theme-sepia-night .type-strip {
    color: #c7bba5;
    background: #2a251e;
}
Screen.theme-sepia-night .modal-error {
    color: #f2a07b;
    background: #3a231c;
}
Screen.theme-sepia-night DataTable > .datatable--odd-row {
    background: #1e1b17;
}

/* ---- Theme: Dark Monochrome ---- */
Screen.theme-dark-mono {
    background: #15171c;
    color: #e4e7ec;
}
ModalScreen.theme-dark-mono {
    background: rgba(8, 10, 14, 0.65);
}
Screen.theme-dark-mono #status-bar {
    background: #2b303b;
    color: #f8fafc;
}
Screen.theme-dark-mono #help-bar {
    background: #1b1e25;
    color: #98a2b3;
    border-bottom: solid #343b48;
}
Screen.theme-dark-mono #binder-pane {
    background: #181b21;
    border-right: solid #343b48;
}
Screen.theme-dark-mono #binder-header,
Screen.theme-dark-mono #reference-header {
    background: #20242c;
    color: #d0d5dd;
}
Screen.theme-dark-mono #binder-pane.pane-active {
    border-right: heavy #e4e7ec;
}
Screen.theme-dark-mono #reference-pane.pane-active {
    border-left: heavy #e4e7ec;
}
Screen.theme-dark-mono #binder-pane.pane-active #binder-header,
Screen.theme-dark-mono #reference-pane.pane-active #reference-header {
    background: #e4e7ec;
    color: #15171c;
}
Screen.theme-dark-mono #binder-tree > .tree--cursor {
    background: #2b303b;
    color: #f8fafc;
    text-style: bold;
}
Screen.theme-dark-mono #binder-tree:focus > .tree--cursor {
    background: #e4e7ec;
    color: #15171c;
    text-style: bold;
}
Screen.theme-dark-mono #binder-tree,
Screen.theme-dark-mono #main-editor,
Screen.theme-dark-mono #reference-editor {
    background: #15171c;
    color: #e4e7ec;
}
Screen.theme-dark-mono #papyrus-hud {
    background: #1b1e25;
    border-bottom: solid #343b48;
}
Screen.theme-dark-mono #papyrus-hud-fields {
    color: #f8fafc;
}
Screen.theme-dark-mono #papyrus-hud-tools {
    color: #98a2b3;
}
Screen.theme-dark-mono #reference-pane {
    background: #181b21;
    border-left: solid #343b48;
}
Screen.theme-dark-mono #message-bar {
    background: #1b1e25;
    color: #98a2b3;
}
Screen.theme-dark-mono .modal-box {
    background: #1b1e25;
    color: #e4e7ec;
    border: double #667085;
}
Screen.theme-dark-mono Input {
    background: #15171c;
    color: #f8fafc;
    border: solid #343b48;
    background-tint: transparent;
}
Screen.theme-dark-mono Input:focus {
    border: solid #98a2b3;
    background-tint: transparent;
}
Screen.theme-dark-mono Input > .input--placeholder,
Screen.theme-dark-mono Input > .input--suggestion {
    color: #667085;
}
Screen.theme-dark-mono Input > .input--cursor {
    background: #e4e7ec;
    color: #15171c;
}
Screen.theme-dark-mono ListView {
    background: #15171c;
    color: #e4e7ec;
    border: solid #343b48;
    background-tint: transparent;
    scrollbar-color: #475467;
    scrollbar-color-hover: #667085;
    scrollbar-color-active: #98a2b3;
    scrollbar-background: #1b1e25;
}
Screen.theme-dark-mono ListView > ListItem {
    color: #e4e7ec;
    padding: 0 1;
}
Screen.theme-dark-mono ListView > ListItem.-highlight {
    background: #2b303b;
    color: #f8fafc;
    text-style: bold;
}
Screen.theme-dark-mono ListView:focus > ListItem.-highlight {
    background: #e4e7ec;
    color: #15171c;
    text-style: bold;
}
Screen.theme-dark-mono .diff-view {
    background: #15171c;
    color: #e4e7ec;
    border: solid #343b48;
}
Screen.theme-dark-mono .modal-wide {
    background: #1b1e25;
    color: #e4e7ec;
    border: double #667085;
}
Screen.theme-dark-mono DataTable {
    background: #15171c;
    color: #e4e7ec;
    border: solid #343b48;
}
Screen.theme-dark-mono DataTable > .datatable--header {
    background: #2b303b;
    color: #f8fafc;
    text-style: bold;
}
Screen.theme-dark-mono .field-label {
    color: #98a2b3;
}
Screen.theme-dark-mono .type-strip {
    color: #cbd5e1;
    background: #20242c;
}
Screen.theme-dark-mono .modal-error {
    color: #fca5a5;
    background: #3b1d24;
}
Screen.theme-dark-mono DataTable > .datatable--cursor {
    background: #e4e7ec;
    color: #15171c;
    text-style: bold;
}

/* ---- Theme: Amber CRT ---- */
Screen.theme-amber-crt {
    background: #141008;
    color: #ffb000;
}
ModalScreen.theme-amber-crt {
    background: rgba(10, 8, 4, 0.65);
}
Screen.theme-amber-crt #status-bar {
    background: #ffb000;
    color: #141008;
}
Screen.theme-amber-crt #help-bar {
    background: #1e170b;
    color: #ffd166;
    border-bottom: solid #996500;
}
Screen.theme-amber-crt #binder-pane {
    background: #191309;
    border-right: solid #996500;
}
Screen.theme-amber-crt #binder-header,
Screen.theme-amber-crt #reference-header {
    background: #241b0c;
    color: #ffd166;
}
Screen.theme-amber-crt #binder-pane.pane-active {
    border-right: heavy #ffb000;
}
Screen.theme-amber-crt #reference-pane.pane-active {
    border-left: heavy #ffb000;
}
Screen.theme-amber-crt #binder-pane.pane-active #binder-header,
Screen.theme-amber-crt #reference-pane.pane-active #reference-header {
    background: #ffb000;
    color: #141008;
}
Screen.theme-amber-crt #binder-tree > .tree--cursor {
    background: #33250c;
    color: #ffe08a;
    text-style: bold;
}
Screen.theme-amber-crt #binder-tree:focus > .tree--cursor {
    background: #ffb000;
    color: #141008;
    text-style: bold;
}
Screen.theme-amber-crt #binder-tree,
Screen.theme-amber-crt #main-editor,
Screen.theme-amber-crt #reference-editor {
    background: #141008;
    color: #ffb000;
}
Screen.theme-amber-crt #papyrus-hud {
    background: #1e170b;
    border-bottom: solid #996500;
}
Screen.theme-amber-crt #papyrus-hud-fields {
    color: #ffe08a;
}
Screen.theme-amber-crt #papyrus-hud-tools {
    color: #cc8800;
}
Screen.theme-amber-crt #reference-pane {
    background: #191309;
    border-left: solid #996500;
}
Screen.theme-amber-crt #message-bar {
    background: #1e170b;
    color: #ffd166;
}
Screen.theme-amber-crt .modal-box {
    background: #1c150a;
    color: #ffb000;
    border: double #ffb000;
}
Screen.theme-amber-crt Input {
    background: #141008;
    color: #ffd166;
    border: solid #996500;
    background-tint: transparent;
}
Screen.theme-amber-crt Input:focus {
    border: solid #ffb000;
    background-tint: transparent;
}
Screen.theme-amber-crt Input > .input--placeholder,
Screen.theme-amber-crt Input > .input--suggestion {
    color: #8c6200;
}
Screen.theme-amber-crt Input > .input--cursor {
    background: #ffb000;
    color: #141008;
}
Screen.theme-amber-crt ListView {
    background: #141008;
    color: #ffb000;
    border: solid #996500;
    background-tint: transparent;
    scrollbar-color: #996500;
    scrollbar-color-hover: #ffb000;
    scrollbar-color-active: #ffd166;
    scrollbar-background: #1e170b;
}
Screen.theme-amber-crt ListView > ListItem {
    color: #ffb000;
    padding: 0 1;
}
Screen.theme-amber-crt ListView > ListItem.-highlight {
    background: #33250c;
    color: #ffe08a;
    text-style: bold;
}
Screen.theme-amber-crt ListView:focus > ListItem.-highlight {
    background: #ffb000;
    color: #141008;
    text-style: bold;
}
Screen.theme-amber-crt .diff-view {
    background: #141008;
    color: #ffb000;
    border: solid #996500;
}
Screen.theme-amber-crt .modal-wide {
    background: #1c150a;
    color: #ffb000;
    border: double #ffb000;
}
Screen.theme-amber-crt DataTable {
    background: #141008;
    color: #ffb000;
    border: solid #996500;
}
Screen.theme-amber-crt DataTable > .datatable--header {
    background: #241b0c;
    color: #ffe08a;
    text-style: bold;
}
Screen.theme-amber-crt .field-label {
    color: #ffd166;
}
Screen.theme-amber-crt .type-strip {
    color: #ffe08a;
    background: #241b0c;
}
Screen.theme-amber-crt .modal-error {
    color: #141008;
    background: #ffb000;
}
Screen.theme-amber-crt DataTable > .datatable--cursor {
    background: #ffb000;
    color: #141008;
    text-style: bold;
}

/* ---- Theme: Phosphor Green ---- */
Screen.theme-phosphor-green {
    background: #07130a;
    color: #33ff66;
}
ModalScreen.theme-phosphor-green {
    background: rgba(3, 10, 5, 0.65);
}
Screen.theme-phosphor-green #status-bar {
    background: #33ff66;
    color: #07130a;
}
Screen.theme-phosphor-green #help-bar {
    background: #0c1f11;
    color: #99ffb3;
    border-bottom: solid #1c8c3a;
}
Screen.theme-phosphor-green #binder-pane {
    background: #0a190e;
    border-right: solid #1c8c3a;
}
Screen.theme-phosphor-green #binder-header,
Screen.theme-phosphor-green #reference-header {
    background: #0e2615;
    color: #99ffb3;
}
Screen.theme-phosphor-green #binder-pane.pane-active {
    border-right: heavy #33ff66;
}
Screen.theme-phosphor-green #reference-pane.pane-active {
    border-left: heavy #33ff66;
}
Screen.theme-phosphor-green #binder-pane.pane-active #binder-header,
Screen.theme-phosphor-green #reference-pane.pane-active #reference-header {
    background: #33ff66;
    color: #07130a;
}
Screen.theme-phosphor-green #binder-tree > .tree--cursor {
    background: #14381e;
    color: #b3ffc6;
    text-style: bold;
}
Screen.theme-phosphor-green #binder-tree:focus > .tree--cursor {
    background: #33ff66;
    color: #07130a;
    text-style: bold;
}
Screen.theme-phosphor-green #binder-tree,
Screen.theme-phosphor-green #main-editor,
Screen.theme-phosphor-green #reference-editor {
    background: #07130a;
    color: #33ff66;
}
Screen.theme-phosphor-green #papyrus-hud {
    background: #0c1f11;
    border-bottom: solid #1c8c3a;
}
Screen.theme-phosphor-green #papyrus-hud-fields {
    color: #b3ffc6;
}
Screen.theme-phosphor-green #papyrus-hud-tools {
    color: #26b84b;
}
Screen.theme-phosphor-green #reference-pane {
    background: #0a190e;
    border-left: solid #1c8c3a;
}
Screen.theme-phosphor-green #message-bar {
    background: #0c1f11;
    color: #99ffb3;
}
Screen.theme-phosphor-green .modal-box {
    background: #0b1c10;
    color: #33ff66;
    border: double #33ff66;
}
Screen.theme-phosphor-green Input {
    background: #07130a;
    color: #99ffb3;
    border: solid #1c8c3a;
    background-tint: transparent;
}
Screen.theme-phosphor-green Input:focus {
    border: solid #33ff66;
    background-tint: transparent;
}
Screen.theme-phosphor-green Input > .input--placeholder,
Screen.theme-phosphor-green Input > .input--suggestion {
    color: #1c8c3a;
}
Screen.theme-phosphor-green Input > .input--cursor {
    background: #33ff66;
    color: #07130a;
}
Screen.theme-phosphor-green ListView {
    background: #07130a;
    color: #33ff66;
    border: solid #1c8c3a;
    background-tint: transparent;
    scrollbar-color: #1c8c3a;
    scrollbar-color-hover: #33ff66;
    scrollbar-color-active: #99ffb3;
    scrollbar-background: #0c1f11;
}
Screen.theme-phosphor-green ListView > ListItem {
    color: #33ff66;
    padding: 0 1;
}
Screen.theme-phosphor-green ListView > ListItem.-highlight {
    background: #14381e;
    color: #b3ffc6;
    text-style: bold;
}
Screen.theme-phosphor-green ListView:focus > ListItem.-highlight {
    background: #33ff66;
    color: #07130a;
    text-style: bold;
}
Screen.theme-phosphor-green .diff-view {
    background: #07130a;
    color: #33ff66;
    border: solid #1c8c3a;
}
Screen.theme-phosphor-green .modal-wide {
    background: #0b1c10;
    color: #33ff66;
    border: double #33ff66;
}
Screen.theme-phosphor-green DataTable {
    background: #07130a;
    color: #33ff66;
    border: solid #1c8c3a;
}
Screen.theme-phosphor-green DataTable > .datatable--header {
    background: #0e2615;
    color: #b3ffc6;
    text-style: bold;
}
Screen.theme-phosphor-green .field-label {
    color: #99ffb3;
}
Screen.theme-phosphor-green .type-strip {
    color: #b3ffc6;
    background: #0e2615;
}
Screen.theme-phosphor-green .modal-error {
    color: #07130a;
    background: #33ff66;
}
Screen.theme-phosphor-green DataTable > .datatable--cursor {
    background: #33ff66;
    color: #07130a;
    text-style: bold;
}

/* ---- Theme: WordStar Classic Blue ---- */
Screen.theme-wordstar-blue {
    background: #000084;
    color: #f0f4ff;
}
ModalScreen.theme-wordstar-blue {
    background: rgba(0, 0, 40, 0.65);
}
Screen.theme-wordstar-blue #status-bar {
    background: #00a8a8;
    color: #000040;
}
Screen.theme-wordstar-blue #help-bar {
    background: #00005c;
    color: #ffff55;
    border-bottom: solid #00a8a8;
}
Screen.theme-wordstar-blue #binder-pane {
    background: #00006e;
    border-right: solid #00a8a8;
}
Screen.theme-wordstar-blue #binder-header,
Screen.theme-wordstar-blue #reference-header {
    background: #000050;
    color: #55ffff;
}
Screen.theme-wordstar-blue #binder-pane.pane-active {
    border-right: heavy #ffff55;
}
Screen.theme-wordstar-blue #reference-pane.pane-active {
    border-left: heavy #ffff55;
}
Screen.theme-wordstar-blue #binder-pane.pane-active #binder-header,
Screen.theme-wordstar-blue #reference-pane.pane-active #reference-header {
    background: #ffff55;
    color: #000040;
}
Screen.theme-wordstar-blue #binder-tree > .tree--cursor {
    background: #0055aa;
    color: #ffff55;
    text-style: bold;
}
Screen.theme-wordstar-blue #binder-tree:focus > .tree--cursor {
    background: #ffff55;
    color: #000040;
    text-style: bold;
}
Screen.theme-wordstar-blue #binder-tree,
Screen.theme-wordstar-blue #main-editor,
Screen.theme-wordstar-blue #reference-editor {
    background: #000084;
    color: #f4f7ff;
}
Screen.theme-wordstar-blue #papyrus-hud {
    background: #00005c;
    border-bottom: solid #00a8a8;
}
Screen.theme-wordstar-blue #papyrus-hud-fields {
    color: #ffff55;
}
Screen.theme-wordstar-blue #papyrus-hud-tools {
    color: #55ffff;
}
Screen.theme-wordstar-blue #reference-pane {
    background: #00006e;
    border-left: solid #00a8a8;
}
Screen.theme-wordstar-blue #message-bar {
    background: #000050;
    color: #ffff55;
}
Screen.theme-wordstar-blue .modal-box {
    background: #00006e;
    color: #f4f7ff;
    border: double #55ffff;
}
Screen.theme-wordstar-blue Input {
    background: #000050;
    color: #ffffff;
    border: solid #00a8a8;
    background-tint: transparent;
}
Screen.theme-wordstar-blue Input:focus {
    border: solid #ffff55;
    background-tint: transparent;
}
Screen.theme-wordstar-blue Input > .input--placeholder,
Screen.theme-wordstar-blue Input > .input--suggestion {
    color: #7799cc;
}
Screen.theme-wordstar-blue Input > .input--cursor {
    background: #ffff55;
    color: #000040;
}
Screen.theme-wordstar-blue ListView {
    background: #000050;
    color: #f4f7ff;
    border: solid #00a8a8;
    background-tint: transparent;
    scrollbar-color: #00a8a8;
    scrollbar-color-hover: #55ffff;
    scrollbar-color-active: #ffff55;
    scrollbar-background: #00006e;
}
Screen.theme-wordstar-blue ListView > ListItem {
    color: #f4f7ff;
    padding: 0 1;
}
Screen.theme-wordstar-blue ListView > ListItem.-highlight {
    background: #0055aa;
    color: #ffff55;
    text-style: bold;
}
Screen.theme-wordstar-blue ListView:focus > ListItem.-highlight {
    background: #00a8a8;
    color: #000040;
    text-style: bold;
}
Screen.theme-wordstar-blue .diff-view {
    background: #000050;
    color: #f4f7ff;
    border: solid #00a8a8;
}
Screen.theme-wordstar-blue .modal-wide {
    background: #00006e;
    color: #f4f7ff;
    border: double #55ffff;
}
Screen.theme-wordstar-blue DataTable {
    background: #000050;
    color: #f4f7ff;
    border: solid #00a8a8;
}
Screen.theme-wordstar-blue DataTable > .datatable--header {
    background: #00a8a8;
    color: #000040;
    text-style: bold;
}
Screen.theme-wordstar-blue .field-label {
    color: #55ffff;
}
Screen.theme-wordstar-blue .type-strip {
    color: #ffff55;
    background: #000050;
}
Screen.theme-wordstar-blue .modal-error {
    color: #ffff55;
    background: #880000;
}
Screen.theme-wordstar-blue DataTable > .datatable--cursor {
    background: #ffff55;
    color: #000040;
    text-style: bold;
}
"""
