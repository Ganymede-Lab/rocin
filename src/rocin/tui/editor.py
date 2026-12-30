"""Clean Prose View Markdown editor widget with extensible YAML frontmatter folding."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual import events
from textual.widgets import TextArea
from textual.widgets.text_area import Edit, EditResult, Selection

from rocin.core.frontmatter import dump_document, extract_title, parse_document, split_frontmatter
from rocin.core.workspace import count_words
from rocin.tui.themes import (
    THEME_ORDER,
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
        self._content_version: int = 0
        self._saved_version: int = 0
        self._saved_canonical: str = ""
        self._dirty_cache_key: tuple[int, bool, Path | None] | None = None
        self._cached_dirty: bool = False
        self.loaded_mtime_ns: int | None = None
        self.conflict_mtime_ns: int | None = None
        self._conflict_backup_ok: bool = True
        self._metrics_cache_key: tuple[int, bool, Path | None] | None = None
        self._cached_doc_title: str = "(No Document)"
        self._cached_word_count: int = 0

    def edit(self, edit: Edit) -> EditResult:
        result = super().edit(edit)
        self._content_version += 1
        return result

    def load_text(self, text: str) -> None:
        super().load_text(text)
        self._content_version += 1

    def undo(self) -> None:
        super().undo()
        self._content_version += 1

    def redo(self) -> None:
        super().redo()
        self._content_version += 1

    @property
    def dirty(self) -> bool:
        if self.file_path is None:
            return False
        if self._content_version == self._saved_version:
            return False
        key = (self._content_version, self.show_frontmatter, self.file_path)
        if self._dirty_cache_key == key:
            return self._cached_dirty
        self._cached_dirty = self.serialize_full_text() != self._saved_canonical
        self._dirty_cache_key = key
        return self._cached_dirty

    def apply_rocin_theme(self, theme_name: str, palette: ThemePalette | None = None) -> None:
        if palette is not None and palette.name not in THEME_ORDER:
            target = f"rocin-{palette.name}"
            self.register_theme(build_editor_theme_from_palette(palette))
            if self.theme == target:
                self._set_theme(target)
            else:
                self.theme = target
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
        displayed = raw if show_frontmatter else (body.lstrip("\n") if has_fm else raw)
        self.load_text(displayed)
        self._saved_canonical = self.serialize_full_text()
        self._saved_version = self._content_version
        self._dirty_cache_key = None
        self._metrics_cache_key = None
        try:
            self.loaded_mtime_ns = path.stat().st_mtime_ns
        except OSError:
            self.loaded_mtime_ns = None
        self.conflict_mtime_ns = None
        self._conflict_backup_ok = True

    def reload_preserving_cursor(self) -> None:
        if self.file_path is None or not self.file_path.exists():
            return
        prev_row, prev_col = self.cursor_location
        self.load_file(self.file_path, show_frontmatter=self.show_frontmatter)
        max_row = max(0, self.document.line_count - 1)
        row = min(prev_row, max_row)
        col = min(prev_col, len(self.document.get_line(row)))
        self.move_cursor((row, col))

    def sync_meta_from_raw(self) -> None:
        """Explicitly refresh parsed metadata from raw YAML when in raw-frontmatter mode."""
        if not self.show_frontmatter:
            return
        meta, _, has_fm = parse_document(self.text)
        self.meta = meta
        self.has_frontmatter = has_fm
        self._metrics_cache_key = None

    def mark_saved(self, mtime_ns: int | None = None) -> None:
        if self.show_frontmatter:
            self.sync_meta_from_raw()
        self._saved_canonical = self.serialize_full_text()
        self._saved_version = self._content_version
        self._dirty_cache_key = None
        self.conflict_mtime_ns = None
        self._conflict_backup_ok = True
        if mtime_ns is not None:
            self.loaded_mtime_ns = mtime_ns
            return
        if self.file_path is not None and self.file_path.exists():
            try:
                self.loaded_mtime_ns = self.file_path.stat().st_mtime_ns
            except OSError:
                # Clear rather than keeping stale pre-save mtime (which would cause a false conflict)
                self.loaded_mtime_ns = None
        else:
            self.loaded_mtime_ns = None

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
        self.load_text("")
        self._saved_canonical = ""
        self._saved_version = self._content_version
        self._dirty_cache_key = None
        self._metrics_cache_key = None
        self.loaded_mtime_ns = None
        self.conflict_mtime_ns = None
        self._conflict_backup_ok = True

    def serialize_full_text(self) -> str:
        """Purely produce complete Markdown + YAML frontmatter without mutating editor state."""
        if self.show_frontmatter:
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
        prev_row, prev_col = self.cursor_location
        was_dirty = self.dirty
        full_text = self.serialize_full_text()
        fm_match, _ = split_frontmatter(full_text)
        fm_lines = full_text[: fm_match.end()].count("\n") if fm_match is not None else 0
        # Account for the blank separator line stripped in Clean Prose view
        if fm_match is not None:
            after_fm = full_text[fm_match.end() :]
            fm_lines += len(after_fm) - len(after_fm.lstrip("\n"))

        meta, body, has_fm = parse_document(full_text)
        self.meta = meta
        self.has_frontmatter = has_fm
        self.show_frontmatter = visible
        displayed = full_text if visible else (body.lstrip("\n") if has_fm else full_text)
        self.load_text(displayed)
        if not was_dirty:
            self._saved_canonical = self.serialize_full_text()
            self._saved_version = self._content_version
        self._dirty_cache_key = None
        self._metrics_cache_key = None

        target_row = (prev_row + fm_lines) if visible else max(0, prev_row - fm_lines)
        max_row = max(0, self.document.line_count - 1)
        row = max(0, min(target_row, max_row))
        col = min(prev_col, len(self.document.get_line(row)))
        self.move_cursor((row, col))

    def _ensure_metrics_cache(self) -> None:
        key = (self._content_version, self.show_frontmatter, self.file_path)
        if self._metrics_cache_key == key:
            return
        raw = self.text
        if self.file_path is None:
            self._cached_doc_title = "(No Document)"
            self._cached_word_count = count_words(raw)
        elif self.show_frontmatter:
            parsed_meta, body, _ = parse_document(raw)
            effective_meta = parsed_meta if parsed_meta else self.meta
            self._cached_doc_title = extract_title(effective_meta, body, self.file_path.stem)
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
        """Position cursor on the prose line below frontmatter and any leading # Title heading."""
        line_count = self.document.line_count
        if line_count <= 0:
            self.move_cursor((0, 0))
            return

        start_row = 0
        if self.show_frontmatter and self.document.get_line(0).strip() == "---":
            for r in range(1, line_count):
                if self.document.get_line(r).strip() == "---":
                    start_row = min(r + 1, line_count - 1)
                    break

        # Skip leading blank lines after frontmatter
        while start_row < line_count - 1 and not self.document.get_line(start_row).strip():
            start_row += 1

        target_row = line_count - 1
        if self.document.get_line(start_row).lstrip().startswith("#"):
            # Advance to the first blank/prose line below the leading H1
            for r in range(start_row + 1, line_count):
                if not self.document.get_line(r).strip():
                    target_row = min(r + 1, line_count - 1)
                    break
            else:
                target_row = min(start_row + 1, line_count - 1)
        else:
            target_row = start_row

        target_col = len(self.document.get_line(target_row))
        self.move_cursor((target_row, target_col))

    def find_next(self, needle: str) -> bool:
        """Find next case-insensitive single-line match directly over TextArea document lines."""
        if not needle or "\n" in needle or "\r" in needle:
            return False
        line_count = self.document.line_count
        if line_count <= 0:
            return False

        needle_low = needle.lower()
        row, col = self.cursor_location
        row = max(0, min(row, line_count - 1))
        # If the current selection already matches the needle, advance past its start;
        # otherwise allow matching right at the current cursor (including offset 0).
        if self.selected_text.lower() == needle_low:
            start_col = min(self.selection.start[1], self.selection.end[1]) + 1
        else:
            start_col = col

        def _find_in_line(line_text: str, from_col: int) -> tuple[int, int] | None:
            # Map lowercase search safely back to original line character columns.
            low_line = line_text.lower()
            if len(low_line) == len(line_text):
                idx = low_line.find(needle_low, from_col)
                if idx != -1:
                    return idx, idx + len(needle)
                return None
            # Unicode case-folding length shift fallback (e.g. 'İ')
            n_len = len(needle)
            for c_idx in range(from_col, max(from_col, len(line_text) - n_len + 1)):
                if line_text[c_idx : c_idx + n_len].lower() == needle_low:
                    return c_idx, c_idx + n_len
            return None

        # Scan from current (row, start_col) to EOF, then wrap from (0, 0) through row.
        for r in range(row, line_count):
            hit = _find_in_line(self.document.get_line(r), start_col if r == row else 0)
            if hit is not None:
                self.selection = Selection((r, hit[0]), (r, hit[1]))
                self.scroll_cursor_visible()
                return True

        for r in range(0, row + 1):
            line = self.document.get_line(r)
            hit = _find_in_line(line, 0)
            if hit is not None:
                self.selection = Selection((r, hit[0]), (r, hit[1]))
                self.scroll_cursor_visible()
                return True
        return False
