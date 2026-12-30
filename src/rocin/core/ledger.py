"""Ledger: safe, declarative YAML query engine for Rocin and Scribe."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from rocin.core.frontmatter import lookup_nested, sanitize_tag, sanitize_terminal_text
from rocin.core.workspace import Note, Workspace

LEDGER_BLOCK_RE = re.compile(
    r"```(?:ledger|rocin|dataview)\s*\r?\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)
DATAVIEW_BLOCK_RE = LEDGER_BLOCK_RE
THIS_VAR_RE = re.compile(r"\{\{\s*this\.([a-zA-Z0-9_.-]+)\s*\}\}")

CLAUSE_RE = re.compile(
    r"\b(TABLE|LIST|FROM|WHERE|SORT|LIMIT)\b",
    re.IGNORECASE,
)

# Tokenizer for WHERE expressions (no eval; strict recursive descent parser)
WHERE_TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<LPAREN>\() |
        (?P<RPAREN>\)) |
        (?P<OP>!=|>=|<=|=|>|<) |
        (?P<STRING>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*') |
        (?P<NUMBER>-?\d+(?:\.\d+)?) |
        (?P<IDENT>[!:a-zA-Z_][a-zA-Z0-9_.:-]*)
    )
    """,
    re.VERBOSE,
)

PRESET_QUERIES: list[tuple[str, str, str]] = [
    (
        "1",
        "Draft Outline",
        "TABLE title, status, pov, word_count, mtime FROM draft SORT mtime DESC",
    ),
    (
        "2",
        "Unfinished",
        'TABLE title, kind, status, word_count FROM draft WHERE status != "final" AND status != "done" SORT mtime DESC',
    ),
    (
        "3",
        "Characters",
        "TABLE title, tags, word_count, mtime FROM character SORT title ASC",
    ),
    (
        "4",
        "All Notes",
        "TABLE kind, title, status, word_count, tags FROM * SORT word_count DESC",
    ),
]


class LedgerSyntaxError(ValueError):
    """Raised when a Ledger query cannot be parsed."""


@dataclass
class LedgerColumn:
    field: str
    label: str


@dataclass
class LedgerRow:
    note: Note
    values: list[str]
    raw_values: list[Any]


@dataclass
class LedgerResult:
    mode: Literal["TABLE", "LIST"]
    columns: list[LedgerColumn]
    rows: list[LedgerRow]
    query: str


@dataclass
class ParsedQuery:
    mode: Literal["TABLE", "LIST"]
    columns: list[LedgerColumn]
    source: str | None
    where_expr: str | None
    sort_specs: list[tuple[str, bool]]  # (field, descending)
    limit: int | None


@dataclass
class LedgerBlock:
    title: str
    query: str


_SUBHEADING_RE = re.compile(r"^\s*#{2,6}\s+(.*)$")
_FROM_TARGET_RE = re.compile(r"\bFROM\s+([^\s]+)", re.IGNORECASE)
MAX_WHERE_DEPTH = 32


def _infer_query_label(query: str, index: int) -> str:
    m = _FROM_TARGET_RE.search(query)
    if m:
        src = m.group(1).strip().strip('"').strip("'")
        if src == "*":
            return "All Notes"
        cleaned = src.replace("-", " ").replace("_", " ").strip()
        if cleaned:
            return cleaned.title()
    return f"Query {index}"


def extract_ledger_blocks_with_titles(markdown_text: str) -> list[LedgerBlock]:
    """Extract ```ledger / ```dataview blocks paired with their nearest Markdown subheading or FROM label."""
    blocks: list[LedgerBlock] = []
    prev_end = 0
    for idx, match in enumerate(LEDGER_BLOCK_RE.finditer(markdown_text), start=1):
        query = match.group(1).strip()
        if not query:
            continue
        preceding = markdown_text[prev_end : match.start()]
        prev_end = match.end()
        heading_title: str | None = None
        for line in reversed(preceding.splitlines()):
            hm = _SUBHEADING_RE.match(line)
            if hm:
                cleaned_heading = hm.group(1).rstrip().rstrip("#").strip()
                if cleaned_heading:
                    heading_title = cleaned_heading
                    break
        title = heading_title or _infer_query_label(query, idx)
        blocks.append(LedgerBlock(title=title, query=query))
    return blocks


def extract_ledger_blocks(markdown_text: str) -> list[str]:
    """Extract all ```ledger ... ``` fenced query blocks from a Markdown document."""
    return [b.query for b in extract_ledger_blocks_with_titles(markdown_text)]


def get_note_field(note: Note, field: str) -> Any:
    """Resolve a built-in virtual field or arbitrary (possibly nested) YAML frontmatter field."""
    key = field.strip()
    low = key.lower()
    if low == "title":
        return note.title
    if low == "kind":
        return note.kind
    if low in ("file", "filename"):
        return note.path.name
    if low == "path":
        return note.rel_path
    if low in ("word_count", "words"):
        return note.word_count
    if low in ("mtime", "modified"):
        return note.mtime
    if low == "tags":
        return list(note.tags)
    if low == "evicted":
        return note.evicted

    found, val = lookup_nested(note.meta, key)
    if found:
        return val
    # Case-insensitive fallback on top-level frontmatter keys
    for mk, mv in note.meta.items():
        if str(mk).lower() == low:
            return mv
    return None


def format_cell_value(field: str, value: Any) -> str:
    if value is None:
        return ""
    low = field.strip().lower()
    if low in ("mtime", "modified") and isinstance(value, (int, float)):
        if not isinstance(value, bool) and math.isfinite(value):
            try:
                return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M")
            except (OverflowError, OSError, ValueError):
                return str(value)
        return str(value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value)


def _substitute_this_vars(query_text: str, context_note: Note | None) -> str:
    if context_note is None or "{{this." not in query_text.replace(" ", ""):
        return query_text

    def repl(match: re.Match[str]) -> str:
        field_name = match.group(1)
        val = get_note_field(context_note, field_name)
        if val is None:
            return ""
        text = format_cell_value(field_name, val)
        return text.replace("\\", "\\\\").replace('"', '\\"').replace("'", "\\'")

    return THIS_VAR_RE.sub(repl, query_text)


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    escape = False
    for ch in text:
        if escape:
            buf.append(ch)
            escape = False
            continue
        if ch == "\\" and quote is not None:
            buf.append(ch)
            escape = True
            continue
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            buf.append(ch)
            continue
        if ch == ",":
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _unquote(text: str) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return re.sub(r"\\(.)", r"\1", s[1:-1])
    return s


def _parse_columns(raw_cols: str, mode: Literal["TABLE", "LIST"]) -> list[LedgerColumn]:
    if mode == "LIST":
        expr = raw_cols.strip()
        if not expr:
            return [LedgerColumn(field="title", label="Title")]
        return [LedgerColumn(field=expr, label=expr.replace("_", " ").title())]

    if not raw_cols.strip():
        return [
            LedgerColumn(field="title", label="Title"),
            LedgerColumn(field="kind", label="Kind"),
            LedgerColumn(field="status", label="Status"),
            LedgerColumn(field="word_count", label="Words"),
        ]

    cols: list[LedgerColumn] = []
    for item in _split_top_level_commas(raw_cols):
        as_match = re.match(r'^(.+?)\s+AS\s+(.+)$', item, re.IGNORECASE)
        if as_match:
            field = as_match.group(1).strip()
            label = _unquote(as_match.group(2))
        else:
            field = item.strip()
            label = field.replace("_", " ").title()
        if not field:
            raise LedgerSyntaxError(f"Empty column in TABLE clause: '{raw_cols}'")
        cols.append(LedgerColumn(field=field, label=label))
    return cols


def parse_query(query_text: str) -> ParsedQuery:
    """Parse a declarative Ledger query string into a ParsedQuery AST."""
    cleaned_lines = [
        line.strip()
        for line in query_text.splitlines()
        if line.strip() and not line.strip().startswith("//")
    ]
    joined = " ".join(cleaned_lines).strip()
    if not joined:
        raise LedgerSyntaxError("Query cannot be empty.")

    # Find top-level clause keywords outside quotes
    matches: list[tuple[int, int, str]] = []
    in_quote: str | None = None
    escape = False
    i = 0
    while i < len(joined):
        ch = joined[i]
        if escape:
            escape = False
            i += 1
            continue
        if ch == "\\" and in_quote is not None:
            escape = True
            i += 1
            continue
        if in_quote is not None:
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            i += 1
            continue
        m = CLAUSE_RE.match(joined, i)
        if m and (i == 0 or not joined[i - 1].isalnum()):
            matches.append((m.start(), m.end(), m.group(1).upper()))
            i = m.end()
            continue
        i += 1

    if not matches or matches[0][0] != 0 or matches[0][2] not in ("TABLE", "LIST"):
        raise LedgerSyntaxError("Query must begin with TABLE or LIST.")

    clauses: dict[str, str] = {}
    mode: Literal["TABLE", "LIST"] = "TABLE" if matches[0][2] == "TABLE" else "LIST"
    for idx, (start, end, kw) in enumerate(matches):
        next_start = matches[idx + 1][0] if idx + 1 < len(matches) else len(joined)
        body = joined[end:next_start].strip()
        if kw in clauses and kw in ("TABLE", "LIST"):
            raise LedgerSyntaxError(f"Duplicate {kw} clause.")
        clauses[kw] = body

    columns = _parse_columns(clauses.get(mode, ""), mode)
    source = _unquote(clauses["FROM"]) if "FROM" in clauses and clauses["FROM"] else None
    where_expr = clauses.get("WHERE") or None

    sort_specs: list[tuple[str, bool]] = []
    if clauses.get("SORT"):
        for item in _split_top_level_commas(clauses["SORT"]):
            tokens = item.split()
            if not tokens:
                continue
            field = tokens[0]
            desc = len(tokens) > 1 and tokens[1].upper() == "DESC"
            if len(tokens) > 1 and tokens[1].upper() not in ("ASC", "DESC"):
                raise LedgerSyntaxError(f"Invalid SORT direction '{tokens[1]}'. Use ASC or DESC.")
            sort_specs.append((field, desc))

    limit: int | None = None
    if clauses.get("LIMIT"):
        raw_lim = clauses["LIMIT"].strip()
        if not raw_lim.isdigit() or int(raw_lim) < 0:
            raise LedgerSyntaxError(f"Invalid LIMIT value '{raw_lim}'. Must be a non-negative integer.")
        limit = int(raw_lim)

    return ParsedQuery(
        mode=mode,
        columns=columns,
        source=source,
        where_expr=where_expr,
        sort_specs=sort_specs,
        limit=limit,
    )


# --- Safe Recursive-Descent WHERE Evaluator ---
def _tokenize_where(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(expr):
        if expr[pos].isspace():
            pos += 1
            continue
        m = WHERE_TOKEN_RE.match(expr, pos)
        if not m:
            raise LedgerSyntaxError(f"Unexpected token in WHERE clause near: '{expr[pos:pos+16]}'")
        kind = m.lastgroup
        assert kind is not None
        val = m.group(kind)
        if kind == "IDENT":
            upper = val.upper()
            if upper in ("AND", "OR", "NOT", "CONTAINS", "!CONTAINS", "EXISTS", "!EXISTS"):
                tokens.append((upper, upper))
            else:
                tokens.append(("IDENT", val))
        else:
            tokens.append((kind, val))
        pos = m.end()
    return tokens


def _coerce_compare(left: Any, right: Any) -> tuple[Any, Any]:
    if isinstance(left, (int, float)) and not isinstance(left, bool):
        if isinstance(right, str):
            try:
                return float(left), float(right)
            except ValueError:
                pass
        elif isinstance(right, (int, float)) and not isinstance(right, bool):
            return float(left), float(right)
    if isinstance(left, bool):
        if isinstance(right, str):
            low = right.lower()
            if low in ("true", "yes", "1"):
                return left, True
            if low in ("false", "no", "0"):
                return left, False
    left_s = "" if left is None else str(left).strip().lower()
    right_s = "" if right is None else str(right).strip().lower()
    return left_s, right_s


def _eval_comparison(actual: Any, op: str, expected: Any) -> bool:
    if op == "CONTAINS":
        if actual is None:
            return False
        exp_low = str(expected).strip().lower()
        if isinstance(actual, list):
            return any(
                exp_low.lstrip(":") in str(item).strip().lower().lstrip(":")
                for item in actual
            )
        return exp_low in str(actual).lower()
    if op == "!CONTAINS":
        return not _eval_comparison(actual, "CONTAINS", expected)

    if op in ("=", "!="):
        if actual is None:
            is_eq = expected in (None, "")
            return is_eq if op == "=" else not is_eq
        if isinstance(actual, list):
            exp_norm = str(expected).strip().lower().lstrip(":")
            matched = any(str(item).strip().lower().lstrip(":") == exp_norm for item in actual)
            return matched if op == "=" else not matched
        lv, rv = _coerce_compare(actual, expected)
        return (lv == rv) if op == "=" else (lv != rv)

    if actual is None:
        return False
    lv, rv = _coerce_compare(actual, expected)
    try:
        if op == ">":
            return lv > rv
        if op == ">=":
            return lv >= rv
        if op == "<":
            return lv < rv
        if op == "<=":
            return lv <= rv
    except TypeError:
        return False
    return False


class _WhereParser:
    """Compile WHERE tokens once into a reusable Note predicate (validates syntax even on 0 notes)."""

    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens = tokens
        self.pos = 0
        self._depth = 0

    def _enter(self) -> None:
        self._depth += 1
        if self._depth > MAX_WHERE_DEPTH:
            raise LedgerSyntaxError(f"WHERE clause nesting exceeds maximum depth ({MAX_WHERE_DEPTH}).")

    def _leave(self) -> None:
        self._depth -= 1

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, expected_kind: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise LedgerSyntaxError("Unexpected end of WHERE clause.")
        if expected_kind is not None and tok[0] != expected_kind:
            raise LedgerSyntaxError(f"Expected {expected_kind}, got '{tok[1]}'.")
        self.pos += 1
        return tok

    def compile(self) -> Any:
        pred = self.parse_or()
        if self.peek() is not None:
            raise LedgerSyntaxError(f"Unexpected token '{self.peek()[1]}' in WHERE clause.")
        return pred

    def parse_or(self) -> Any:
        left = self.parse_and()
        while self.peek() and self.peek()[0] == "OR":
            self.consume("OR")
            right = self.parse_and()
            prev, nxt = left, right
            left = lambda note, _a=prev, _b=nxt: _a(note) or _b(note)
        return left

    def parse_and(self) -> Any:
        left = self.parse_not()
        while self.peek() and self.peek()[0] == "AND":
            self.consume("AND")
            right = self.parse_not()
            prev, nxt = left, right
            left = lambda note, _a=prev, _b=nxt: _a(note) and _b(note)
        return left

    def parse_not(self) -> Any:
        if self.peek() and self.peek()[0] == "NOT":
            self._enter()
            try:
                self.consume("NOT")
                inner = self.parse_not()
                return lambda note, _fn=inner: not _fn(note)
            finally:
                self._leave()
        return self.parse_primary()

    def _parse_value(self) -> Any:
        tok = self.consume()
        kind, raw = tok
        if kind == "STRING":
            return _unquote(raw)
        if kind == "NUMBER":
            return float(raw) if "." in raw else int(raw)
        if kind == "IDENT":
            low = raw.lower()
            if low == "true":
                return True
            if low == "false":
                return False
            if low in ("null", "none"):
                return None
            return raw
        raise LedgerSyntaxError(f"Expected value, got '{raw}'.")

    def parse_primary(self) -> Any:
        tok = self.peek()
        if tok is None:
            raise LedgerSyntaxError("Unexpected end of WHERE expression.")
        if tok[0] == "LPAREN":
            self._enter()
            try:
                self.consume("LPAREN")
                inner = self.parse_or()
                self.consume("RPAREN")
                return inner
            finally:
                self._leave()

        field_tok = self.consume("IDENT")
        field_name = field_tok[1]

        nxt = self.peek()
        if nxt is None or nxt[0] in ("AND", "OR", "RPAREN"):
            return lambda note, _f=field_name: bool(get_note_field(note, _f))
        if nxt[0] == "EXISTS":
            self.consume("EXISTS")
            return lambda note, _f=field_name: (
                (v := get_note_field(note, _f)) is not None and v != "" and v != []
            )
        if nxt[0] == "!EXISTS":
            self.consume("!EXISTS")
            return lambda note, _f=field_name: (
                (v := get_note_field(note, _f)) is None or v == "" or v == []
            )
        if nxt[0] in ("OP", "CONTAINS", "!CONTAINS"):
            op_tok = self.consume()
            expected = self._parse_value()
            op_str = op_tok[1]
            return lambda note, _f=field_name, _op=op_str, _exp=expected: _eval_comparison(
                get_note_field(note, _f), _op, _exp
            )
        raise LedgerSyntaxError(f"Expected operator after '{field_name}', got '{nxt[1]}'.")


def _matches_source(note: Note, source: str | None) -> bool:
    if not source or source in ("*", "all"):
        return True
    s = source.strip().lower()
    if s.startswith(":") or s.startswith("#"):
        target = sanitize_tag(s.lstrip("#")).lower()
        return any(t.lower() == target for t in note.tags)
    if s in ("draft", "entries"):
        return note.kind in ("scene", "entry") or note.rel_path.lower().startswith(("draft/", "entries/"))
    if note.kind.lower() == s:
        return True
    top_dir = note.rel_path.split("/", 1)[0].lower()
    return top_dir == s


def _sort_key(note: Note, field: str) -> tuple[int, int, Any]:
    val = get_note_field(note, field)
    if val is None or val == "":
        return (1, 2, "")
    if isinstance(val, bool):
        return (0, 0, float(int(val)))
    if isinstance(val, (int, float)):
        if math.isfinite(val):
            return (0, 0, float(val))
        return (0, 1, str(val).lower())
    if isinstance(val, list):
        return (0, 1, " ".join(str(x) for x in val).lower())
    return (0, 1, str(val).lower())


def run_ledger_query(
    workspace: Workspace,
    query_text: str,
    context_note: Note | None = None,
) -> LedgerResult:
    """Execute a declarative Ledger query against all notes in workspace."""
    expanded = _substitute_this_vars(query_text, context_note)
    parsed = parse_query(expanded)

    raw_notes = workspace.iter_notes()
    if context_note is not None:
        ctx_resolved = context_note.path.resolve()
        raw_notes = [
            context_note if n.path.resolve() == ctx_resolved else n
            for n in raw_notes
        ]
    notes = [n for n in raw_notes if _matches_source(n, parsed.source)]

    if parsed.where_expr:
        tokens = _tokenize_where(parsed.where_expr)
        predicate = _WhereParser(tokens).compile()
        notes = [note for note in notes if predicate(note)]

    if parsed.sort_specs:
        # Apply Python's stable sort in reverse priority order, keeping blanks/nulls last
        # for both ASC and DESC directions.
        for field, descending in reversed(parsed.sort_specs):
            present = [n for n in notes if (v := get_note_field(n, field)) is not None and v != ""]
            missing = [n for n in notes if (v := get_note_field(n, field)) is None or v == ""]
            present.sort(key=lambda n, f=field: _sort_key(n, f), reverse=descending)
            notes = present + missing
    else:
        notes.sort(key=lambda n: n.mtime, reverse=True)

    if parsed.limit is not None:
        notes = notes[: parsed.limit]

    rows: list[LedgerRow] = []
    for note in notes:
        raw_vals = [get_note_field(note, col.field) for col in parsed.columns]
        fmt_vals = [format_cell_value(col.field, val) for col, val in zip(parsed.columns, raw_vals)]
        rows.append(LedgerRow(note=note, values=fmt_vals, raw_values=raw_vals))

    return LedgerResult(
        mode=parsed.mode,
        columns=parsed.columns,
        rows=rows,
        query=expanded,
    )


def format_result_text(result: LedgerResult) -> str:
    """Format a LedgerResult as a crisp aligned text table or bulleted list."""
    if not result.rows:
        return "(No matching notes)"

    if result.mode == "LIST":
        lines = []
        for row in result.rows:
            val = sanitize_terminal_text(row.values[0] if row.values else row.note.title)
            rel = sanitize_terminal_text(row.note.rel_path)
            lines.append(f"- {val}  ({rel})")
        return "\n".join(lines)

    def clean_cell(text: str) -> str:
        return " ".join(sanitize_terminal_text(text).replace("\t", " ").splitlines())

    headers = [clean_cell(col.label) for col in result.columns]
    clean_rows = [[clean_cell(val) for val in row.values] for row in result.rows]
    widths = [len(h) for h in headers]
    for row_vals in clean_rows:
        for idx, val in enumerate(row_vals):
            widths[idx] = max(widths[idx], min(len(val), 48))

    def clip(text: str, width: int) -> str:
        if len(text) <= width:
            return text.ljust(width)
        return (text[: max(1, width - 1)] + "…").ljust(width)

    header_line = "  ".join(clip(h, widths[i]) for i, h in enumerate(headers))
    rule_line = "  ".join("─" * widths[i] for i in range(len(headers)))
    body_lines = [
        "  ".join(clip(val, widths[i]) for i, val in enumerate(row_vals))
        for row_vals in clean_rows
    ]
    return "\n".join([header_line, rule_line, *body_lines])


def format_result_json(result: LedgerResult) -> str:
    """Serialize a LedgerResult to JSON for scripting and pipelines."""
    payload = {
        "mode": result.mode,
        "query": result.query,
        "columns": [{"field": c.field, "label": c.label} for c in result.columns],
        "rows": [
            {
                "file": row.note.rel_path,
                "kind": row.note.kind,
                "values": {
                    col.field: row.values[i] for i, col in enumerate(result.columns)
                },
            }
            for row in result.rows
        ],
    }
    return json.dumps(payload, indent=2)

# Backward-compatible aliases (prefer Ledger* names in new code)
DataviewSyntaxError = LedgerSyntaxError
DataviewColumn = LedgerColumn
DataviewRow = LedgerRow
DataviewResult = LedgerResult
extract_dataview_blocks = extract_ledger_blocks
run_dataview_query = run_ledger_query
