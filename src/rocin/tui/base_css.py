"""Base Textual layout CSS and palette-driven theme CSS renderer for Rocin."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rocin.tui.themes import ThemePalette

BASE_CSS = """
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

#preview-pane {
    width: 42%;
    min-width: 30;
    border-left: solid $accent;
    layout: vertical;
}

#preview-pane.hidden {
    display: none;
}

#preview-header {
    height: 1;
    padding: 0 1;
    text-style: bold;
}

#preview-scroll {
    height: 1fr;
    padding: 1 2;
}

#preview-markdown {
    height: auto;
}

#outliner-list {
    height: 16;
    margin: 1 0;
}

#replace-preview {
    height: 12;
    margin: 1 0;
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

#dv-note-blocks {
    text-style: bold;
}

#welcome-list,
#storage-list {
    height: 6;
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
"""


def render_theme_css(p: ThemePalette) -> str:
    """Render complete Textual CSS rules for a single ThemePalette."""
    t = f"theme-{p.name}"
    return f"""
Screen.{t} {{
    background: {p.bg};
    color: {p.fg};
    scrollbar-color: {p.scroll};
    scrollbar-color-hover: {p.scroll_hover};
    scrollbar-color-active: {p.scroll_active};
    scrollbar-background: {p.scroll_bg};
}}
ModalScreen.{t} {{
    background: {p.modal_backdrop};
    scrollbar-color: {p.scroll};
    scrollbar-color-hover: {p.scroll_hover};
    scrollbar-color-active: {p.scroll_active};
    scrollbar-background: {p.scroll_bg};
}}
Screen.{t} #status-bar {{
    background: {p.status_bg};
    color: {p.status_fg};
}}
Screen.{t} #help-bar {{
    background: {p.surface_alt};
    color: {p.muted};
    border-bottom: solid {p.border};
}}
Screen.{t} #binder-pane {{
    background: {p.surface};
    border-right: solid {p.border};
}}
Screen.{t} #binder-header,
Screen.{t} #reference-header {{
    background: {p.header_bg};
    color: {p.header_fg};
}}
Screen.{t} #binder-pane.pane-active {{
    border-right: heavy {p.active_bg};
}}
Screen.{t} #reference-pane.pane-active,
Screen.{t} #preview-pane.pane-active {{
    border-left: heavy {p.active_bg};
}}
Screen.{t} #binder-pane.pane-active #binder-header,
Screen.{t} #reference-pane.pane-active #reference-header,
Screen.{t} #preview-pane.pane-active #preview-header {{
    background: {p.active_bg};
    color: {p.active_fg};
}}
Screen.{t} #binder-tree {{
    background: {p.surface};
    color: {p.fg};
    scrollbar-color: {p.scroll};
    scrollbar-color-hover: {p.scroll_hover};
    scrollbar-color-active: {p.scroll_active};
    scrollbar-background: {p.scroll_bg};
}}
Screen.{t} #binder-tree > .tree--cursor {{
    background: {p.cursor_bg};
    color: {p.cursor_fg};
    text-style: bold;
}}
Screen.{t} #binder-tree:focus > .tree--cursor {{
    background: {p.active_bg};
    color: {p.active_fg};
    text-style: bold;
}}
Screen.{t} #binder-tree > .tree--highlight {{
    background: {p.hover_bg};
    color: {p.hover_fg};
}}
Screen.{t} #binder-tree > .tree--guides {{
    color: {p.border};
}}
Screen.{t} #editor-shell,
Screen.{t} #main-editor {{
    background: {p.bg};
    color: {p.fg};
}}
Screen.{t} #papyrus-hud {{
    background: {p.surface_alt};
    border-bottom: solid {p.border};
}}
Screen.{t} #papyrus-hud-fields {{
    color: {p.status_fg if p.name == "paper" else p.fg};
}}
Screen.{t} #papyrus-hud-tools {{
    color: {p.subtle};
}}
Screen.{t} #reference-pane,
Screen.{t} #reference-editor,
Screen.{t} #preview-pane,
Screen.{t} #preview-scroll,
Screen.{t} #preview-markdown {{
    background: {p.surface_alt};
    color: {p.fg};
}}
Screen.{t} #preview-pane {{
    border-left: solid {p.border};
}}
Screen.{t} #preview-header {{
    background: {p.header_bg};
    color: {p.header_fg};
}}
Screen.{t} #preview-scroll {{
    scrollbar-color: {p.scroll};
    scrollbar-color-hover: {p.scroll_hover};
    scrollbar-color-active: {p.scroll_active};
    scrollbar-background: {p.scroll_bg};
}}
Screen.{t} #reference-pane {{
    border-left: solid {p.border};
}}
Screen.{t} #message-bar {{
    background: {p.surface_alt};
    color: {p.muted};
}}
Screen.{t} .modal-box,
Screen.{t} .modal-wide {{
    background: {p.modal_bg};
    color: {p.modal_fg};
    border: double {p.modal_border};
}}
Screen.{t} Input {{
    background: {p.input_bg};
    color: {p.input_fg};
    border: solid {p.input_border};
    background-tint: transparent;
}}
Screen.{t} Input:focus {{
    border: solid {p.input_focus};
    background-tint: transparent;
}}
Screen.{t} Input > .input--placeholder,
Screen.{t} Input > .input--suggestion {{
    color: {p.placeholder};
}}
Screen.{t} Input > .input--cursor {{
    background: {p.active_bg};
    color: {p.active_fg};
}}
Screen.{t} Input > .input--selection {{
    background: {p.cursor_bg};
    color: {p.cursor_fg};
}}
Screen.{t} ListView {{
    background: {p.input_bg};
    color: {p.modal_fg};
    border: solid {p.input_border};
    background-tint: transparent;
    scrollbar-color: {p.scroll};
    scrollbar-color-hover: {p.scroll_hover};
    scrollbar-color-active: {p.scroll_active};
    scrollbar-background: {p.scroll_bg};
}}
Screen.{t} ListView:focus {{
    background-tint: transparent;
}}
Screen.{t} ListView > ListItem {{
    color: {p.modal_fg};
    padding: 0 1;
}}
Screen.{t} ListView > ListItem.-hovered {{
    background: {p.hover_bg};
    color: {p.hover_fg};
}}
Screen.{t} ListView > ListItem.-highlight {{
    background: {p.cursor_bg};
    color: {p.cursor_fg};
    text-style: bold;
}}
Screen.{t} ListView:focus > ListItem.-highlight {{
    background: {p.active_bg};
    color: {p.active_fg};
    text-style: bold;
}}
Screen.{t} .field-label {{
    color: {p.muted};
}}
Screen.{t} .type-strip {{
    color: {p.strip_fg};
    background: {p.strip_bg};
}}
Screen.{t} .modal-error {{
    color: {p.error_fg};
    background: {p.error_bg};
}}
Screen.{t} .diff-view {{
    background: {p.input_bg};
    color: {p.modal_fg};
    border: solid {p.input_border};
}}
Screen.{t} DataTable {{
    background: {p.input_bg};
    color: {p.modal_fg};
    border: solid {p.input_border};
    scrollbar-color: {p.scroll};
    scrollbar-color-hover: {p.scroll_hover};
    scrollbar-color-active: {p.scroll_active};
    scrollbar-background: {p.scroll_bg};
}}
Screen.{t} DataTable > .datatable--header {{
    background: {p.status_bg};
    color: {p.status_fg};
    text-style: bold;
}}
Screen.{t} DataTable > .datatable--cursor {{
    background: {p.active_bg};
    color: {p.active_fg};
    text-style: bold;
}}
Screen.{t} DataTable > .datatable--even-row {{
    background: {p.row_even};
}}
Screen.{t} DataTable > .datatable--odd-row {{
    background: {p.row_odd};
}}
"""
