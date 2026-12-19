"""Built-in writing-friendly themes for Rocin, anchored by vim-paper."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from rich.style import Style
from textual.widgets.text_area import TextAreaTheme

from rocin.tui.base_css import BASE_CSS as _BASE_CSS
from rocin.tui.base_css import render_theme_css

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


def resolve_theme_name(name: str | None, available: list[str] | None = None) -> str:
    order = available if available else THEME_ORDER
    if not name:
        return order[0]
    mapped = THEME_ALIASES.get(name, name)
    return mapped if mapped in order else order[0]


def next_theme(current: str, available: list[str] | None = None) -> str:
    order = available if available else THEME_ORDER
    resolved = resolve_theme_name(current, available=order)
    idx = order.index(resolved)
    return order[(idx + 1) % len(order)]


def build_editor_theme_from_palette(p: ThemePalette) -> TextAreaTheme:
    """Derive a matching TextAreaTheme dynamically from any ThemePalette (built-in or YAML)."""
    return TextAreaTheme(
        name=f"rocin-{p.name}",
        base_style=Style(color=p.fg, bgcolor=p.bg),
        gutter_style=Style(color=p.subtle, bgcolor=p.bg),
        cursor_style=Style(color=p.bg, bgcolor=p.fg),
        cursor_line_style=Style(bgcolor=p.surface_alt),
        cursor_line_gutter_style=Style(color=p.muted, bgcolor=p.surface_alt, bold=True),
        bracket_matching_style=Style(bgcolor=p.cursor_bg, bold=True),
        selection_style=Style(color=p.cursor_fg, bgcolor=p.cursor_bg),
        syntax_styles={
            "heading": Style(color=p.fg, bold=True),
            "heading.marker": Style(color=p.subtle),
            "bold": Style(color=p.fg, bold=True),
            "italic": Style(color=p.muted, italic=True),
            "strikethrough": Style(color=p.subtle, strike=True),
            "inline_code": Style(color=p.strip_fg, bgcolor=p.surface),
            "info_string": Style(color=p.muted),
            "list.marker": Style(color=p.border_strong, bold=True),
            "link.label": Style(color=p.border_strong, underline=True),
            "link.uri": Style(color=p.subtle),
            "punctuation.special": Style(color=p.subtle),
            "punctuation.delimiter": Style(color=p.subtle),
            "punctuation.bracket": Style(color=p.subtle),
            "comment": Style(color=p.subtle, italic=True),
            "yaml.field": Style(color=p.border_strong, bold=True),
            "string": Style(color=p.strip_fg),
            "number": Style(color=p.border_strong),
            "boolean": Style(color=p.border_strong),
        },
    )


def discover_theme_palettes(
    workspace: Any | None = None,
) -> tuple[list[str], dict[str, ThemePalette], dict[str, str]]:
    """Return (theme_order, palettes_by_name, labels_by_name) merging built-ins + themes/*.yaml."""
    order = list(THEME_ORDER)
    palettes: dict[str, ThemePalette] = dict(THEME_PALETTES)
    labels: dict[str, str] = dict(THEME_LABELS)

    if workspace is None:
        return order, palettes, labels

    from rocin.core.extensibility import discover_custom_themes

    custom = discover_custom_themes(workspace)
    for slug, info in custom.items():
        base_name = info.get("base", "sepia-night")
        base_palette = THEME_PALETTES.get(base_name, THEME_PALETTES["sepia-night"])
        colors = dict(info.get("colors") or {})
        palette = replace(base_palette, name=slug, **colors)
        palettes[slug] = palette
        origin_tag = "project" if info.get("origin") == "project" else "custom"
        labels[slug] = f"{info.get('label', slug)} ({origin_tag})"
        if slug not in order:
            order.append(slug)

    return order, palettes, labels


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



@dataclass(frozen=True)
class ThemePalette:
    name: str
    bg: str
    fg: str
    surface: str
    surface_alt: str
    status_bg: str
    status_fg: str
    header_bg: str
    header_fg: str
    border: str
    border_strong: str
    active_bg: str
    active_fg: str
    cursor_bg: str
    cursor_fg: str
    hover_bg: str
    hover_fg: str
    muted: str
    subtle: str
    placeholder: str
    input_bg: str
    input_fg: str
    input_border: str
    input_focus: str
    modal_bg: str
    modal_fg: str
    modal_border: str
    modal_backdrop: str
    error_fg: str
    error_bg: str
    strip_fg: str
    strip_bg: str
    scroll: str
    scroll_hover: str
    scroll_active: str
    scroll_bg: str
    row_even: str
    row_odd: str


THEME_PALETTES: dict[str, ThemePalette] = {
    "paper": ThemePalette(
        name="paper",
        bg="#eae2cc",
        fg="#2a2621",
        surface="#e2dac4",
        surface_alt="#e6dec8",
        status_bg="#d4cbb3",
        status_fg="#2a2621",
        header_bg="#d9d0b8",
        header_fg="#3d372f",
        border="#c2b89f",
        border_strong="#8a806e",
        active_bg="#2a2621",
        active_fg="#eae2cc",
        cursor_bg="#cfc4a8",
        cursor_fg="#24201b",
        hover_bg="#dcd3bc",
        hover_fg="#24201b",
        muted="#575045",
        subtle="#6e6658",
        placeholder="#7a705f",
        input_bg="#e2dac4",
        input_fg="#2a2621",
        input_border="#b8ae97",
        input_focus="#575045",
        modal_bg="#eae2cc",
        modal_fg="#2a2621",
        modal_border="#8a806e",
        modal_backdrop="rgba(42, 38, 33, 0.48)",
        error_fg="#9e2a2b",
        error_bg="#e6d3c8",
        strip_fg="#423c33",
        strip_bg="#e2dac4",
        scroll="#b8ae97",
        scroll_hover="#8a806e",
        scroll_active="#575045",
        scroll_bg="#dad1ba",
        row_even="#e6dec8",
        row_odd="#e2dac4",
    ),
    "sepia-night": ThemePalette(
        name="sepia-night",
        bg="#1e1b17",
        fg="#d8cebc",
        surface="#231f1a",
        surface_alt="#25211b",
        status_bg="#2c2721",
        status_fg="#e2d9c8",
        header_bg="#2c2721",
        header_fg="#d8cebc",
        border="#3a332a",
        border_strong="#7d7364",
        active_bg="#d8cebc",
        active_fg="#1e1b17",
        cursor_bg="#363027",
        cursor_fg="#eae0ce",
        hover_bg="#2d2821",
        hover_fg="#eae0ce",
        muted="#a59b8a",
        subtle="#968b79",
        placeholder="#7d7364",
        input_bg="#1e1b17",
        input_fg="#e2d9c8",
        input_border="#4a4237",
        input_focus="#a59b8a",
        modal_bg="#231f1a",
        modal_fg="#d8cebc",
        modal_border="#7d7364",
        modal_backdrop="rgba(10, 9, 7, 0.65)",
        error_fg="#f2a07b",
        error_bg="#3a231c",
        strip_fg="#c2b7a3",
        strip_bg="#2c2721",
        scroll="#4a4237",
        scroll_hover="#7d7364",
        scroll_active="#a59b8a",
        scroll_bg="#231f1a",
        row_even="#25211b",
        row_odd="#1e1b17",
    ),
    "dark-mono": ThemePalette(
        name="dark-mono",
        bg="#15171c",
        fg="#e4e7ec",
        surface="#181b21",
        surface_alt="#1b1e25",
        status_bg="#2b303b",
        status_fg="#f8fafc",
        header_bg="#20242c",
        header_fg="#d0d5dd",
        border="#343b48",
        border_strong="#667085",
        active_bg="#e4e7ec",
        active_fg="#15171c",
        cursor_bg="#2b303b",
        cursor_fg="#f8fafc",
        hover_bg="#242933",
        hover_fg="#f8fafc",
        muted="#98a2b3",
        subtle="#98a2b3",
        placeholder="#667085",
        input_bg="#15171c",
        input_fg="#f8fafc",
        input_border="#343b48",
        input_focus="#98a2b3",
        modal_bg="#1b1e25",
        modal_fg="#e4e7ec",
        modal_border="#667085",
        modal_backdrop="rgba(8, 10, 14, 0.65)",
        error_fg="#fca5a5",
        error_bg="#3b1d24",
        strip_fg="#cbd5e1",
        strip_bg="#20242c",
        scroll="#475467",
        scroll_hover="#667085",
        scroll_active="#98a2b3",
        scroll_bg="#1b1e25",
        row_even="#181b21",
        row_odd="#15171c",
    ),
    "amber-crt": ThemePalette(
        name="amber-crt",
        bg="#141008",
        fg="#ffb000",
        surface="#191309",
        surface_alt="#1e170b",
        status_bg="#ffb000",
        status_fg="#141008",
        header_bg="#241b0c",
        header_fg="#ffd166",
        border="#996500",
        border_strong="#ffb000",
        active_bg="#ffb000",
        active_fg="#141008",
        cursor_bg="#33250c",
        cursor_fg="#ffe08a",
        hover_bg="#2a1f0d",
        hover_fg="#ffe08a",
        muted="#ffd166",
        subtle="#cc8800",
        placeholder="#8c6200",
        input_bg="#141008",
        input_fg="#ffd166",
        input_border="#996500",
        input_focus="#ffb000",
        modal_bg="#1e170b",
        modal_fg="#ffb000",
        modal_border="#ffb000",
        modal_backdrop="rgba(10, 8, 4, 0.65)",
        error_fg="#141008",
        error_bg="#ffb000",
        strip_fg="#ffd166",
        strip_bg="#241b0c",
        scroll="#996500",
        scroll_hover="#ffb000",
        scroll_active="#ffd166",
        scroll_bg="#1e170b",
        row_even="#191309",
        row_odd="#141008",
    ),
    "phosphor-green": ThemePalette(
        name="phosphor-green",
        bg="#07130a",
        fg="#33ff66",
        surface="#0a190e",
        surface_alt="#0c1f11",
        status_bg="#33ff66",
        status_fg="#07130a",
        header_bg="#0e2615",
        header_fg="#99ffb3",
        border="#1c8c3a",
        border_strong="#33ff66",
        active_bg="#33ff66",
        active_fg="#07130a",
        cursor_bg="#14381e",
        cursor_fg="#b3ffc6",
        hover_bg="#102d18",
        hover_fg="#b3ffc6",
        muted="#99ffb3",
        subtle="#26b84b",
        placeholder="#1c8c3a",
        input_bg="#07130a",
        input_fg="#99ffb3",
        input_border="#1c8c3a",
        input_focus="#33ff66",
        modal_bg="#0b1c10",
        modal_fg="#33ff66",
        modal_border="#33ff66",
        modal_backdrop="rgba(3, 10, 5, 0.65)",
        error_fg="#07130a",
        error_bg="#33ff66",
        strip_fg="#99ffb3",
        strip_bg="#0e2615",
        scroll="#1c8c3a",
        scroll_hover="#33ff66",
        scroll_active="#99ffb3",
        scroll_bg="#0c1f11",
        row_even="#0a190e",
        row_odd="#07130a",
    ),
    "wordstar-blue": ThemePalette(
        name="wordstar-blue",
        bg="#000084",
        fg="#f0f4ff",
        surface="#00006e",
        surface_alt="#00005c",
        status_bg="#00a8a8",
        status_fg="#000040",
        header_bg="#00005c",
        header_fg="#ffff55",
        border="#00a8a8",
        border_strong="#55ffff",
        active_bg="#ffff55",
        active_fg="#000040",
        cursor_bg="#0055aa",
        cursor_fg="#ffff55",
        hover_bg="#003a8c",
        hover_fg="#ffff55",
        muted="#ffff55",
        subtle="#55ffff",
        placeholder="#7799cc",
        input_bg="#000050",
        input_fg="#ffffff",
        input_border="#00a8a8",
        input_focus="#ffff55",
        modal_bg="#00006e",
        modal_fg="#f4f7ff",
        modal_border="#55ffff",
        modal_backdrop="rgba(0, 0, 40, 0.65)",
        error_fg="#ffff55",
        error_bg="#880000",
        strip_fg="#ffff55",
        strip_bg="#000050",
        scroll="#00a8a8",
        scroll_hover="#55ffff",
        scroll_active="#ffff55",
        scroll_bg="#00006e",
        row_even="#00006e",
        row_odd="#000050",
    ),
}



ROCIN_CSS = _BASE_CSS + "".join(render_theme_css(THEME_PALETTES[name]) for name in THEME_ORDER)
