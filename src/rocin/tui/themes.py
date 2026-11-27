"""Built-in WordStar and minimal monochrome themes for Rocin."""

from __future__ import annotations

THEME_ORDER = [
    "wordstar-blue",
    "amber-crt",
    "phosphor-green",
    "dark-mono",
    "light-paper",
]

THEME_LABELS = {
    "wordstar-blue": "WordStar Classic Blue",
    "amber-crt": "Amber CRT",
    "phosphor-green": "Phosphor Green",
    "dark-mono": "Dark Monochrome",
    "light-paper": "Light Paper",
}


def next_theme(current: str) -> str:
    if current not in THEME_ORDER:
        return THEME_ORDER[0]
    idx = THEME_ORDER.index(current)
    return THEME_ORDER[(idx + 1) % len(THEME_ORDER)]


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
    padding: 0 2;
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
    background: rgba(0, 0, 0, 0.65);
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

/* ---- Theme: Light Paper ---- */
Screen.theme-light-paper {
    background: #fbf8f1;
    color: #1f1d1a;
}
Screen.theme-light-paper #status-bar {
    background: #2b2723;
    color: #fbf8f1;
}
Screen.theme-light-paper #help-bar {
    background: #f1ece0;
    color: #4a443b;
    border-bottom: solid #cfc7b8;
}
Screen.theme-light-paper #binder-pane {
    background: #f4efe4;
    border-right: solid #cfc7b8;
}
Screen.theme-light-paper #binder-header,
Screen.theme-light-paper #reference-header {
    background: #e8e1d1;
    color: #2b2723;
}
Screen.theme-light-paper #binder-tree,
Screen.theme-light-paper #main-editor,
Screen.theme-light-paper #reference-editor {
    background: #fbf8f1;
    color: #1f1d1a;
}
Screen.theme-light-paper #reference-pane {
    background: #f4efe4;
    border-left: solid #cfc7b8;
}
Screen.theme-light-paper #message-bar {
    background: #f1ece0;
    color: #4a443b;
}
Screen.theme-light-paper .modal-box {
    background: #f4efe4;
    color: #1f1d1a;
    border: double #5c5449;
}
"""
