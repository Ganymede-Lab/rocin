"""Extensible YAML frontmatter, tag handling, and template rendering."""

from __future__ import annotations

import re
from typing import Any

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - fallback when PyYAML is unavailable
    yaml = None

FRONTMATTER_RE = re.compile(r"\A(---\r?\n)((?:.*?\r?\n)?)(---(?:\r?\n|\Z))", re.DOTALL)
INLINE_TAG_RE = re.compile(r"(?<!\w):[a-zA-Z][a-zA-Z0-9_-]*")

MAX_YAML_BYTES = 512_000
MAX_YAML_NODES = 10_000

_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ANSI_CSI_RE = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def sanitize_terminal_text(text: str) -> str:
    """Strip ANSI/OSC escape sequences and C0/C1 control characters from untrusted text."""
    cleaned = _ANSI_OSC_RE.sub("", text)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    return _CTRL_CHARS_RE.sub("", cleaned)


if yaml is not None:

    class _NoAliasSafeLoader(yaml.SafeLoader):  # type: ignore[misc]
        """YAML SafeLoader that rejects aliases (anti-billion-laughs) and caps total nodes."""

        max_nodes: int = MAX_YAML_NODES

        def __init__(self, stream: Any) -> None:
            super().__init__(stream)
            self._node_count = 0

        def compose_node(self, parent: Any, index: Any) -> Any:
            if self.check_event(yaml.AliasEvent):
                raise yaml.YAMLError("YAML aliases are disallowed for security.")
            self._node_count += 1
            if self._node_count > self.max_nodes:
                raise yaml.YAMLError(f"YAML document exceeds node limit ({self.max_nodes}).")
            return super().compose_node(parent, index)


def safe_load_yaml(
    raw: str,
    *,
    max_bytes: int = MAX_YAML_BYTES,
    max_nodes: int = MAX_YAML_NODES,
) -> Any:
    """Safely parse YAML with byte-size limit, alias rejection, node cap, and recursion guard."""
    if yaml is None:
        return None
    if len(raw.encode("utf-8", errors="ignore")) > max_bytes:
        raise ValueError(f"YAML input exceeds size limit ({max_bytes} bytes).")

    class _BoundedLoader(_NoAliasSafeLoader):
        pass

    _BoundedLoader.max_nodes = max_nodes
    try:
        return yaml.load(raw, Loader=_BoundedLoader)
    except RecursionError as exc:
        raise ValueError("YAML nesting depth exceeded.") from exc


def sanitize_tag(raw_tag: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "", raw_tag.lstrip(":"))
    return f":{cleaned}" if cleaned else ""


def split_frontmatter(content: str) -> tuple[re.Match[str] | None, str]:
    cleaned = content.lstrip("\ufeff") if content.startswith("\ufeff") else content
    match = FRONTMATTER_RE.match(cleaned)
    if not match:
        return None, cleaned
    return match, cleaned[match.end() :]


def _unescape_scalar(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return re.sub(r'\\(["\\])', r"\1", value[1:-1])
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def _fallback_parse_yaml(raw_yaml: str) -> dict[str, Any]:
    """Minimal key: value fallback if PyYAML is not installed."""
    meta: dict[str, Any] = {}
    for line in raw_yaml.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, val = stripped.split(":", 1)
        key = key.strip()
        if key:
            meta[key] = _unescape_scalar(val)
    return meta


def parse_document(content: str) -> tuple[dict[str, Any], str, bool]:
    """Parse a Markdown document into (frontmatter_dict, body, has_frontmatter)."""
    cleaned = content.lstrip("\ufeff") if content.startswith("\ufeff") else content
    fm_match, body = split_frontmatter(cleaned)
    if fm_match is None:
        return {}, cleaned, False

    raw_yaml = fm_match.group(2)
    if not raw_yaml.strip():
        return {}, body, True

    if yaml is not None:
        try:
            loaded = safe_load_yaml(raw_yaml)
            if isinstance(loaded, dict):
                return dict(loaded), body, True
            if loaded is None:
                # Comments-only frontmatter block
                return {}, body, True
            # Non-mapping scalar/list between `---` lines is a Markdown horizontal rule,
            # not YAML frontmatter — preserve the full document so prose is never swallowed.
            return {}, cleaned, False
        except (yaml.YAMLError, ValueError, TypeError, RecursionError):
            fallback = _fallback_parse_yaml(raw_yaml)
            if fallback:
                return fallback, body, True
            return {}, cleaned, False
    fallback = _fallback_parse_yaml(raw_yaml)
    if fallback:
        return fallback, body, True
    return {}, cleaned, False


def dump_frontmatter(meta: dict[str, Any]) -> str:
    """Serialize frontmatter dict to YAML while preserving key order."""
    if not meta:
        return ""
    if yaml is not None:
        dumped = yaml.safe_dump(
            meta,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        )
        return dumped if dumped.endswith("\n") else dumped + "\n"

    lines: list[str] = []
    for key, value in meta.items():
        if isinstance(value, str):
            if any(ch in value for ch in (":", "#", '"', "'", "\n")):
                escaped = value.replace("\\", "\\\\").replace('"', '\\"')
                lines.append(f'{key}: "{escaped}"')
            else:
                lines.append(f"{key}: {value}")
        elif isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                lines.append(f"  - {item}")
        else:
            lines.append(f"{key}: {value}")
    return "\n".join(lines) + "\n"


def dump_document(meta: dict[str, Any], body: str, include_empty_frontmatter: bool = False) -> str:
    """Recombine frontmatter metadata and Markdown body."""
    if not meta and not include_empty_frontmatter:
        return body
    fm_text = dump_frontmatter(meta)
    return f"---\n{fm_text}---\n{body}"


def _tags_from_meta(meta: dict[str, Any]) -> list[str]:
    raw = meta.get("tags")
    tags: list[str] = []
    if isinstance(raw, str):
        for token in raw.split():
            cleaned = sanitize_tag(token)
            if cleaned:
                tags.append(cleaned)
    elif isinstance(raw, list):
        for item in raw:
            cleaned = sanitize_tag(str(item))
            if cleaned:
                tags.append(cleaned)
    return tags


def extract_tags(content: str, meta: dict[str, Any] | None = None) -> list[str]:
    """Extract sorted unique :tags from frontmatter (string or list) and body."""
    found: set[str] = set()
    if meta is not None:
        found.update(_tags_from_meta(meta))
    else:
        parsed_meta, _, _ = parse_document(content)
        found.update(_tags_from_meta(parsed_meta))
    found.update(INLINE_TAG_RE.findall(content))
    return sorted(found)


def merge_tags_into_meta(meta: dict[str, Any], extra_tags: list[str]) -> dict[str, Any]:
    """Return a copy of meta with extra_tags merged & deduplicated case-insensitively."""
    updated = dict(meta)
    clean_extra = [t for t in (sanitize_tag(raw) for raw in extra_tags) if t]
    if not clean_extra:
        return updated

    raw = updated.get("tags")
    if isinstance(raw, list):
        existing = [str(item) for item in raw]
        seen = {sanitize_tag(item).lower() for item in existing}
        merged = list(existing)
        for tag in clean_extra:
            if tag.lower() not in seen:
                merged.append(tag)
                seen.add(tag.lower())
        updated["tags"] = merged
        return updated

    existing_tokens = raw.split() if isinstance(raw, str) else []
    seen = {sanitize_tag(tok).lower() for tok in existing_tokens}
    merged_tokens = list(existing_tokens)
    for tag in clean_extra:
        if tag.lower() not in seen:
            merged_tokens.append(tag)
            seen.add(tag.lower())
    updated["tags"] = " ".join(merged_tokens)
    return updated


def inject_tags_into_rendered(rendered: str, extra_tags: list[str]) -> str:
    """Inject extra_tags into rendered Markdown preserving original template formatting."""
    clean_extra = [t for t in (sanitize_tag(raw) for raw in extra_tags) if t]
    if not clean_extra:
        return rendered

    def merge_line(existing_raw: str) -> str:
        existing_tokens = existing_raw.split()
        seen = {sanitize_tag(t).lower() for t in existing_tokens}
        merged = list(existing_tokens)
        for tag in clean_extra:
            if tag.lower() not in seen:
                merged.append(tag)
                seen.add(tag.lower())
        return " ".join(merged)

    tag_re = re.compile(r"^(tags:)[ \t]*(.*)$", re.MULTILINE)
    fm_match, body = split_frontmatter(rendered)
    if fm_match is not None:
        frontmatter = fm_match.group(2)
        if tag_re.search(frontmatter):
            new_fm = tag_re.sub(
                lambda m: f"{m.group(1)} {merge_line(m.group(2))}",
                frontmatter,
                count=1,
            )
        else:
            sep = "" if (not frontmatter or frontmatter.endswith("\n")) else "\n"
            new_fm = f"{frontmatter}{sep}tags: {merge_line('')}\n"
        return f"{fm_match.group(1)}{new_fm}{fm_match.group(3)}{body}"

    if tag_re.search(rendered):
        return tag_re.sub(
            lambda m: f"{m.group(1)} {merge_line(m.group(2))}",
            rendered,
            count=1,
        )
    sep = "\n" if rendered.endswith("\n") else "\n\n"
    return f"{rendered}{sep}tags: {merge_line('')}\n"


def extract_title(meta: dict[str, Any], body: str, fallback: str) -> str:
    """Resolve note title from frontmatter title/name, first H1 heading, or fallback."""
    for key in ("title", "name"):
        val = meta.get(key)
        if val is not None:
            text = str(val).strip()
            if text:
                return text

    heading = re.search(r"^#\s+(.+?)\s*$", body, re.MULTILINE)
    if heading:
        return heading.group(1).strip()
    return fallback


def render_template(
    template_text: str,
    title: str,
    date_str: str,
    extra_vars: dict[str, str] | None = None,
) -> str:
    """Single-pass placeholder expansion (prevents accidental double expansion)."""
    safe_yaml_title = title.replace("\\", "\\\\").replace('"', '\\"')
    tokens: dict[str, str] = {
        '"{{TITLE}}"': f'"{safe_yaml_title}"',
        "{{TITLE}}": title,
        "{{DATE}}": date_str,
    }
    if extra_vars:
        for key, value in extra_vars.items():
            clean_key = key.strip().upper()
            if not clean_key:
                continue
            safe_val = value.replace("\\", "\\\\").replace('"', '\\"')
            tokens[f'"{{{{{clean_key}}}}}"'] = f'"{safe_val}"'
            tokens[f"{{{{{clean_key}}}}}"] = value

    # Sort longer keys first so quoted forms win over unquoted forms.
    ordered_keys = sorted(tokens.keys(), key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(k) for k in ordered_keys))
    return pattern.sub(lambda m: tokens[m.group(0)], template_text)


def _lookup_nested(meta: dict[str, Any], key_path: str) -> tuple[bool, Any]:
    current: Any = meta
    for part in key_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return False, None
    return True, current


def parse_where_clauses(clauses: list[str]) -> list[tuple[str, str]]:
    """Parse ['pov=Don Quixote', 'status=draft'] into [(key, expected), ...]."""
    parsed: list[tuple[str, str]] = []
    for clause in clauses:
        if "=" not in clause:
            raise ValueError(f"Invalid filter '{clause}'. Expected format: key=value")
        key, value = clause.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"Invalid filter '{clause}'. Key cannot be empty.")
        parsed.append((key, value.strip()))
    return parsed


def matches_where(meta: dict[str, Any], filters: list[tuple[str, str]]) -> bool:
    """Check whether frontmatter satisfies all key=value filter predicates."""
    for key, expected in filters:
        found, actual = _lookup_nested(meta, key)
        if not found or actual is None:
            return False
        exp_low = expected.lower()
        if isinstance(actual, list):
            if not any(
                str(item).strip().lower().lstrip(":") == exp_low.lstrip(":")
                for item in actual
            ):
                return False
        elif isinstance(actual, bool):
            if str(actual).lower() != exp_low:
                return False
        else:
            actual_str = str(actual).strip().lower()
            if key.lower() == "tags":
                tokens = [tok.lstrip(":") for tok in actual_str.split()]
                if exp_low.lstrip(":") not in tokens:
                    return False
            elif actual_str != exp_low:
                return False
    return True
