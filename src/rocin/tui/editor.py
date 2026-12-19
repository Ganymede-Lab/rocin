"""Clean Prose View Markdown editor widget with extensible YAML frontmatter folding."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual import events
from textual.widgets import TextArea

from rocin.core.frontmatter import dump_document, extract_title, parse_document
from rocin.core.workspace import count_words
from rocin.tui.themes import (
    ThemePalette,
    build_editor_theme_from_palette,
    build_editor_themes,
    resolve_theme_name,
)


class RocinEditor(TextArea):
    """WordStar-inspired Markdown editor with Clean Prose View and raw YAML toggle."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            language="markdown",
            soft_wrap=True,
            show_line_numbers=False,
            tab_behavior="indent",
            **kwargs,
        )
        for ta_theme in build_editor_themes():
            self.register_theme(ta_theme)
        self.theme = "rocin-paper"
        self.file_path: Path | None = None
        self.meta: dict[str, Any] = {}
        self.has_frontmatter: bool = False
        self.show_frontmatter: bool = False
        self.typewriter_scroll: bool = False
        self._baseline_text: str | None = ""
        self.loaded_mtime_ns: int | None = None
        self.conflict_mtime_ns: int | None = None
        self._metrics_cache_key: tuple[str, bool, Path | None] | None = None
        self._cached_doc_title: str = "(No Document)"
        self._cached_word_count: int = 0

    @property
    def dirty(self) -> bool:
        if self.file_path is None:
            return False
        if self._baseline_text is None:
            return True
        return self.text != self._baseline_text

    def apply_rocin_theme(self, theme_name: str, palette: ThemePalette | None = None) -> None:
        if palette is not None and palette.name not in ("paper", "sepia-night", "dark-mono", "amber-crt", "phosphor-green", "wordstar-blue"):
            self.register_theme(build_editor_theme_from_palette(palette))
            self.theme = f"rocin-{palette.name}"
            return
        resolved = resolve_theme_name(theme_name)
        self.theme = f"rocin-{resolved}"

    async def _on_key(self, event: events.Key) -> None:
        interceptor = getattr(self.app, "intercept_chord_key", None)
        if interceptor is not None and interceptor(event):
            return
        await super()._on_key(event)

    def load_file(self, path: Path, show_frontmatter: bool = False) -> None:
        raw = path.read_text(encoding="utf-8", errors="replace")
        meta, body, has_fm = parse_document(raw)
        self.file_path = path
        self.meta = meta
        self.has_frontmatter = has_fm
        self.show_frontmatter = show_frontmatter
        self._metrics_cache_key = None
        displayed = raw if show_frontmatter else (body.lstrip("\n") if has_fm else raw)
        self._baseline_text = displayed
        self.load_text(displayed)
        try:
            self.loaded_mtime_ns = path.stat().st_mtime_ns
        except OSError:
            self.loaded_mtime_ns = None
        self.conflict_mtime_ns = None

    def reload_preserving_cursor(self) -> None:
        if self.file_path is None or not self.file_path.exists():
            return
        prev_row, prev_col = self.cursor_location
        self.load_file(self.file_path, show_frontmatter=self.show_frontmatter)
        max_row = max(0, self.document.line_count - 1)
        row = min(prev_row, max_row)
        col = min(prev_col, len(self.document.get_line(row)))
        self.move_cursor((row, col))

    def mark_saved(self) -> None:
        self._baseline_text = self.text
        self.conflict_mtime_ns = None
        if self.file_path is not None and self.file_path.exists():
            try:
                self.loaded_mtime_ns = self.file_path.stat().st_mtime_ns
            except OSError:
                pass

    def disk_mtime_ns(self) -> int | None:
        if self.file_path is None or not self.file_path.exists():
            return None
        try:
            return self.file_path.stat().st_mtime_ns
        except OSError:
            return None

    def has_external_change(self) -> bool:
        current = self.disk_mtime_ns()
        if current is None or self.loaded_mtime_ns is None:
            return False
        return current != self.loaded_mtime_ns

    def clear_document(self) -> None:
        self.file_path = None
        self.meta = {}
        self.has_frontmatter = False
        self._baseline_text = ""
        self.load_text("")
        self.loaded_mtime_ns = None
        self.conflict_mtime_ns = None

    def serialize_full_text(self) -> str:
        """Produce complete Markdown + YAML frontmatter preserving all custom keys."""
        if self.show_frontmatter:
            # Refresh parsed metadata from edited raw YAML while keeping verbatim text
            meta, _, has_fm = parse_document(self.text)
            self.meta = meta
            self.has_frontmatter = has_fm
            text = self.text
            return text if text.endswith("\n") else text + "\n"

        body = self.text
        if self.has_frontmatter or self.meta:
            prefix = "\n" if body and not body.startswith("\n") else ""
            combined = dump_document(self.meta, f"{prefix}{body}", include_empty_frontmatter=self.has_frontmatter)
            return combined if combined.endswith("\n") else combined + "\n"
        return body if body.endswith("\n") else body + "\n"

    def set_frontmatter_visible(self, visible: bool) -> None:
        if visible == self.show_frontmatter or self.file_path is None:
            self.show_frontmatter = visible
            return
        was_dirty = self.dirty
        full_text = self.serialize_full_text()
        meta, body, has_fm = parse_document(full_text)
        self.meta = meta
        self.has_frontmatter = has_fm
        self.show_frontmatter = visible
        displayed = full_text if visible else (body.lstrip("\n") if has_fm else full_text)
        self._baseline_text = None if was_dirty else displayed
        self.load_text(displayed)

    def _ensure_metrics_cache(self) -> None:
        raw = self.text
        key = (raw, self.show_frontmatter, self.file_path)
        if self._metrics_cache_key == key:
            return
        if self.file_path is None:
            self._cached_doc_title = "(No Document)"
            self._cached_word_count = count_words(raw)
        elif self.show_frontmatter:
            _, body, _ = parse_document(raw)
            self._cached_doc_title = extract_title(self.meta, body, self.file_path.stem)
            self._cached_word_count = count_words(body)
        else:
            self._cached_doc_title = extract_title(self.meta, raw, self.file_path.stem)
            self._cached_word_count = count_words(raw)
        self._metrics_cache_key = key

    @property
    def doc_title(self) -> str:
        if self.file_path is None:
            return "(No Document)"
        self._ensure_metrics_cache()
        return self._cached_doc_title

    @property
    def doc_status(self) -> str:
        val = self.meta.get("status")
        return str(val) if val else ""

    @property
    def word_count(self) -> int:
        self._ensure_metrics_cache()
        return self._cached_word_count

    def on_text_area_selection_changed(self, event: TextArea.SelectionChanged) -> None:
        if self.typewriter_scroll and self.size.height > 4:
            row = self.cursor_location[0]
            target_y = max(0, row - self.size.height // 2)
            self.scroll_to(y=target_y, animate=False)

    # --- WordStar-style inline Markdown formatting helpers ---
    def wrap_selection(self, left: str, right: str) -> None:
        selected = self.selected_text
        if selected:
            self.replace(f"{left}{selected}{right}", self.selection.start, self.selection.end)
        else:
            row, col = self.cursor_location
            self.insert(f"{left}{right}")
            self.move_cursor((row, col + len(left)))

    def cycle_heading(self) -> None:
        row, col = self.cursor_location
        line = self.document.get_line(row)
        stripped = line.lstrip("#")
        hashes = len(line) - len(stripped)
        body = stripped.lstrip(" ") if hashes else line
        next_hashes = (hashes + 1) % 4  # 0 -> # -> ## -> ### -> 0
        new_line = (f"{'#' * next_hashes} {body}" if next_hashes else body)
        self.replace(new_line, (row, 0), (row, len(line)))
        self.move_cursor((row, min(len(new_line), col + (len(new_line) - len(line)))))

    def toggle_blockquote(self) -> None:
        row, col = self.cursor_location
        line = self.document.get_line(row)
        if line.startswith("> "):
            new_line = line[2:]
        else:
            new_line = f"> {line}"
        self.replace(new_line, (row, 0), (row, len(line)))
        self.move_cursor((row, max(0, col + (len(new_line) - len(line)))))

    def insert_scene_break(self) -> None:
        self.insert("\n\n* * *\n\n")

    def jump_top(self) -> None:
        self.move_cursor((0, 0))
        self.scroll_to(y=0, animate=False)

    def jump_bottom(self) -> None:
        last_row = max(0, self.document.line_count - 1)
        last_col = len(self.document.get_line(last_row))
        self.move_cursor((last_row, last_col))

    def move_cursor_to_body(self) -> None:
        """Position cursor on the prose line below a leading # Title heading."""
        lines = self.text.splitlines()
        if not lines:
            self.move_cursor((0, 0))
            return
        if len(lines) == 1 and lines[0].lstrip().startswith("#"):
            self.insert("\n\n", location=(0, len(lines[0])))
            self._baseline_text = self.text
            self.move_cursor((2, 0))
            return
        # Jump to the first empty/prose line after the heading block
        target_row = len(lines) - 1
        for idx, line in enumerate(lines):
            if idx == 0 and line.lstrip().startswith("#"):
                continue
            if idx > 0 and not line.strip():
                target_row = min(idx + 1, self.document.line_count - 1)
                break
        target_col = len(self.document.get_line(target_row))
        self.move_cursor((target_row, target_col))

    def find_next(self, needle: str) -> bool:
        if not needle:
            return False
        text_low = self.text.lower()
        needle_low = needle.lower()
        row, col = self.cursor_location
        lines = self.text.splitlines(keepends=True)
        offset = sum(len(lines[i]) for i in range(min(row, len(lines)))) + col
        pos = text_low.find(needle_low, offset + 1)
        if pos == -1:
            pos = text_low.find(needle_low, 0)
        if pos == -1:
            return False
        # Convert character offset back to (row, col)
        acc = 0
        for r, line_text in enumerate(lines):
            if acc + len(line_text) > pos:
                c = pos - acc
                self.selection = ((r, c), (r, c + len(needle)))
                return True
            acc += len(line_text)
        return False
