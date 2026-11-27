"""Built-in writing-friendly themes for Rocin, anchored by vim-paper."""

from __future__ import annotations

from rich.style import Style
from textual.widgets.text_area import TextAreaTheme

THEME_ORDER = [
    "paper",
    "dark-mono",
    "amber-crt",
    "phosphor-green",
    "wordstar-blue",
]

THEME_LABELS = {
    "paper": "Paper (vim-paper)",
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
        # Inspired by Yorick Peterse's vim-paper (#F2EEDE notebook paper, #D8D5C7 highlight)
        TextAreaTheme(
            name="rocin-paper",
            base_style=Style(color="#1c1b18", bgcolor="#f2eede"),
            gutter_style=Style(color="#8a8475", bgcolor="#f2eede"),
            cursor_style=Style(color="#f2eede", bgcolor="#1c1b18"),
            cursor_line_style=Style(bgcolor="#e8e3d2"),
            cursor_line_gutter_style=Style(color="#555249", bgcolor="#e8e3d2", bold=True),
            bracket_matching_style=Style(bgcolor="#d8d5c7", bold=True),
            selection_style=Style(color="#1c1b18", bgcolor="#d8d5c7"),
            syntax_styles={
                "heading": Style(color="#1c1b18", bold=True),
                "heading.marker": Style(color="#8a8475"),
                "bold": Style(color="#1c1b18", bold=True),
                "italic": Style(color="#3a3730", italic=True),
                "strikethrough": Style(color="#8a8475", strike=True),
                "inline_code": Style(color="#216609", bgcolor="#e6e1d0"),
                "info_string": Style(color="#555249"),
                "list.marker": Style(color="#7d7768", bold=True),
                "link.label": Style(color="#1e5fa8", underline=True),
                "link.uri": Style(color="#6b6558"),
                "punctuation.special": Style(color="#6b6558"),
                "punctuation.delimiter": Style(color="#7d7768"),
                "punctuation.bracket": Style(color="#7d7768"),
                "comment": Style(color="#7d7768", italic=True),
                "yaml.field": Style(color="#8c3b2b", bold=True),
                "string": Style(color="#216609"),
                "number": Style(color="#8c3b2b"),
                "boolean": Style(color="#1e5fa8"),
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
    width: 72;
    max-width: 92%;
    height: auto;
    max-height: 85%;
    padding: 1 2;
    border: double $accent;
}

.modal-title {
    text-style: bold;
    margin-bottom: 1;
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

/* ---- Theme: Paper (inspired by Yorick Peterse's vim-paper) ---- */
Screen.theme-paper {
    background: #f2eede;
    color: #1c1b18;
    scrollbar-color: #c2bcab;
    scrollbar-color-hover: #8a8475;
    scrollbar-color-active: #555249;
    scrollbar-background: #eae5d5;
}
Screen.theme-paper #status-bar {
    background: #d8d5c7;
    color: #1c1b18;
}
Screen.theme-paper #help-bar {
    background: #eae5d5;
    color: #555249;
    border-bottom: solid #c9c3b2;
}
Screen.theme-paper #binder-pane {
    background: #eae5d5;
    border-right: solid #c9c3b2;
}
Screen.theme-paper #binder-header,
Screen.theme-paper #reference-header {
    background: #dfdacc;
    color: #3a3730;
}
Screen.theme-paper #binder-tree {
    background: #eae5d5;
    color: #2b2924;
}
Screen.theme-paper #binder-tree > .tree--cursor {
    background: #d8d5c7;
    color: #1c1b18;
    text-style: bold;
}
Screen.theme-paper #binder-tree > .tree--highlight {
    background: #e2ddcd;
    color: #1c1b18;
}
Screen.theme-paper #binder-tree > .tree--guides {
    color: #c2bcab;
}
Screen.theme-paper #editor-shell,
Screen.theme-paper #main-editor {
    background: #f2eede;
    color: #1c1b18;
}
Screen.theme-paper #reference-pane,
Screen.theme-paper #reference-editor {
    background: #eeead9;
    color: #1c1b18;
}
Screen.theme-paper #reference-pane {
    border-left: solid #c9c3b2;
}
Screen.theme-paper #message-bar {
    background: #eae5d5;
    color: #555249;
}
Screen.theme-paper .modal-box {
    background: #f2eede;
    color: #1c1b18;
    border: double #8a8475;
}
Screen.theme-paper Input {
    background: #eae5d5;
    color: #1c1b18;
    border: tall #c9c3b2;
}
Screen.theme-paper Input:focus {
    border: tall #555249;
}
Screen.theme-paper ListView {
    background: #eae5d5;
    color: #1c1b18;
    border: solid #c9c3b2;
}
Screen.theme-paper ListItem.--highlight {
    background: #d8d5c7;
    color: #1c1b18;
}

/* ---- Theme: Dark Monochrome ---- */
Screen.theme-dark-mono {
    background: #15171c;
    color: #e4e7ec;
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
Screen.theme-dark-mono #binder-tree,
Screen.theme-dark-mono #main-editor,
Screen.theme-dark-mono #reference-editor {
    background: #15171c;
    color: #e4e7ec;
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

/* ---- Theme: Amber CRT ---- */
Screen.theme-amber-crt {
    background: #141008;
    color: #ffb000;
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
Screen.theme-amber-crt #binder-tree,
Screen.theme-amber-crt #main-editor,
Screen.theme-amber-crt #reference-editor {
    background: #141008;
    color: #ffb000;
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

/* ---- Theme: Phosphor Green ---- */
Screen.theme-phosphor-green {
    background: #07130a;
    color: #33ff66;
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
Screen.theme-phosphor-green #binder-tree,
Screen.theme-phosphor-green #main-editor,
Screen.theme-phosphor-green #reference-editor {
    background: #07130a;
    color: #33ff66;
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

/* ---- Theme: WordStar Classic Blue ---- */
Screen.theme-wordstar-blue {
    background: #000084;
    color: #f0f4ff;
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
Screen.theme-wordstar-blue #binder-tree,
Screen.theme-wordstar-blue #main-editor,
Screen.theme-wordstar-blue #reference-editor {
    background: #000084;
    color: #f4f7ff;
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
"""
