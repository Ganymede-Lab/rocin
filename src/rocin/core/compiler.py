"""Compile an ordered Binder manuscript to Markdown, SMF HTML, or Pandoc/Typst outputs."""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from rocin.core.binder import Binder
from rocin.core.frontmatter import parse_document
from rocin.core.icloud import is_icloud_evicted, materialize_icloud_file
from rocin.core.workspace import (
    Workspace,
    atomic_write_text,
    ensure_no_symlink_components,
    slugify,
)


def detect_compile_backends() -> dict[str, bool]:
    return {
        "markdown": True,
        "html": True,
        "pandoc": shutil.which("pandoc") is not None,
        "typst": shutil.which("typst") is not None,
    }


def _strip_leading_h1(body: str) -> str:
    """Trim blank lines and demote any scene-level H1 (`# Title`) to H3 (`### Title`)."""
    trimmed = body.strip()
    if not trimmed:
        return ""
    lines = trimmed.splitlines()
    if re.match(r"^#\s+\S", lines[0]):
        lines[0] = "###" + lines[0][1:]
    return "\n".join(lines)


def build_compiled_markdown(
    workspace: Workspace,
    title: str | None = None,
    author: str | None = None,
    scene_break: str = "* * *",
) -> str:
    binder = Binder(workspace)
    items = binder.flatten_draft_for_compile()

    doc_title = title or workspace.name.replace("-", " ").replace("_", " ").title()
    parts: list[str] = [f"# {doc_title}\n"]
    if author:
        parts.append(f"*{author}*\n")

    missing_cloud: list[str] = []
    for _, heading, file_path in items:
        if file_path is not None and is_icloud_evicted(file_path):
            if not materialize_icloud_file(file_path):
                missing_cloud.append(f"{heading} ({file_path.name})")
    if missing_cloud:
        listed = ", ".join(missing_cloud)
        raise RuntimeError(
            f"Cannot compile: scene(s) still offloaded in iCloud: {listed}. "
            "Download them in Finder or connect to iCloud and retry."
        )

    prev_was_scene = False
    for depth, heading, file_path in items:
        if file_path is None:
            level = min(depth + 1, 4)
            parts.append(f"\n{'#' * level} {heading}\n")
            prev_was_scene = False
            continue

        raw = file_path.read_text(encoding="utf-8", errors="replace")
        _, body, _ = parse_document(raw)
        clean_body = _strip_leading_h1(body)
        if not clean_body:
            continue
        if prev_was_scene:
            parts.append(f"\n{scene_break}\n")
        parts.append(f"\n{clean_body}\n")
        prev_was_scene = True

    return "\n".join(parts).strip() + "\n"


def _escape_css_string(text: str) -> str:
    """Safely escape text for inclusion inside a CSS double-quoted string in <style>."""
    cleaned = " ".join(text.splitlines()).strip()
    cleaned = cleaned.replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ")
    return cleaned


def _escape_typst_string(text: str) -> str:
    """Safely escape text for a Typst double-quoted string literal."""
    cleaned = " ".join(text.splitlines()).strip()
    return cleaned.replace("\\", "\\\\").replace('"', '\\"')


def _escape_typst_markup(text: str) -> str:
    """Escape Typst markup/code characters so scene text cannot execute Typst functions or break syntax."""
    return re.sub(r"([\\#<>@$*_\[\]=])", r"\\\1", text)


def _inline_md_to_html(text: str) -> str:
    escaped = html.escape(text)
    # Protect inline backtick code spans from bold/italic regex substitutions.
    tokens = re.split(r"(`[^`]+`)", escaped)
    out: list[str] = []
    for idx, part in enumerate(tokens):
        if idx % 2 == 1 and len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            out.append(f"<code>{part[1:-1]}</code>")
        else:
            part = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", part)
            part = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", part)
            out.append(part)
    return "".join(out)


def markdown_to_smf_html(md_text: str, title: str, author: str = "") -> str:
    """Convert compiled Markdown to Standard Manuscript Format print-ready HTML."""
    blocks = re.split(r"\n\s*\n", md_text.strip())
    html_parts: list[str] = []
    first_chapter = True
    author_injected = False
    author_md_marker = f"*{author.strip()}*" if author.strip() else ""

    for block in blocks:
        stripped = block.strip()
        if not stripped:
            continue
        if author_md_marker and stripped == author_md_marker:
            if not author_injected:
                html_parts.append(f'<p class="author">{html.escape(author.strip())}</p>')
                author_injected = True
            continue
        if stripped in {"* * *", "---", "***"}:
            html_parts.append('<p class="scene-break">#</p>')
            continue
        heading_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            text = _inline_md_to_html(heading_match.group(2).strip())
            if level == 1:
                html_parts.append(f'<h1 class="book-title">{text}</h1>')
                if author.strip() and not author_injected:
                    html_parts.append(f'<p class="author">{html.escape(author.strip())}</p>')
                    author_injected = True
            elif level == 2:
                cls = "chapter" if first_chapter else "chapter page-break"
                first_chapter = False
                html_parts.append(f'<h2 class="{cls}">{text}</h2>')
            else:
                html_parts.append(f"<h{level}>{text}</h{level}>")
            continue
        if stripped.startswith(">"):
            quote_lines = [line.lstrip("> ").strip() for line in stripped.splitlines()]
            html_parts.append(
                f"<blockquote>{_inline_md_to_html(' '.join(quote_lines))}</blockquote>"
            )
            continue
        joined = " ".join(line.strip() for line in stripped.splitlines())
        html_parts.append(f"<p>{_inline_md_to_html(joined)}</p>")

    if author.strip() and not author_injected:
        html_parts.insert(0, f'<p class="author">{html.escape(author.strip())}</p>')

    body_html = "\n    ".join(html_parts)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)}</title>
  <style>
    @page {{
      size: letter;
      margin: 1in;
      @top-right {{
        content: "{_escape_css_string(title)} / " counter(page);
        font-family: "Courier New", Courier, monospace;
        font-size: 10pt;
      }}
    }}
    body {{
      max-width: 6.5in;
      margin: 1in auto;
      font-family: "Courier New", Courier, monospace;
      font-size: 12pt;
      line-height: 2.0;
      color: #111;
      background: #fff;
    }}
    h1.book-title {{
      text-align: center;
      text-transform: uppercase;
      margin-top: 2in;
      margin-bottom: 0.5in;
      font-size: 14pt;
    }}
    p.author {{
      text-align: center;
      margin-bottom: 2in;
    }}
    h2.chapter {{
      text-align: center;
      margin-top: 1.5in;
      margin-bottom: 0.5in;
      font-size: 12pt;
      text-transform: uppercase;
    }}
    .page-break {{
      page-break-before: always;
      break-before: page;
    }}
    p {{
      text-indent: 0.5in;
      margin: 0;
    }}
    p.scene-break {{
      text-indent: 0;
      text-align: center;
      margin: 1em 0;
    }}
    blockquote {{
      margin: 1em 0.5in;
    }}
  </style>
</head>
<body>
  <article>
    {body_html}
  </article>
</body>
</html>
"""


def _compile_with_typst(
    md_text: str, out_path: Path, title: str, author: str, root_dir: Path
) -> None:
    typst_bin = shutil.which("typst")
    if not typst_bin:
        raise RuntimeError(
            "Typst is not installed. Install it via `brew install typst` or compile to markdown/html."
        )
    escaped_title = _escape_typst_string(title)
    escaped_author = _escape_typst_string(author)
    typ_lines = [
        f'#set document(title: "{escaped_title}", author: "{escaped_author}")',
        '#set page(paper: "us-letter", margin: 1in, numbering: "1")',
        '#set text(font: "Courier New", size: 12pt)',
        '#set par(leading: 1.4em, first-line-indent: 0.5in)',
        "",
    ]
    for block in re.split(r"\n\s*\n", md_text.strip()):
        s = block.strip()
        if not s:
            continue
        if s in {"* * *", "---", "***"}:
            typ_lines.append('#align(center)[#text[#sym.hash]]\n')
        elif s.startswith("# "):
            typ_lines.append(f'= {_escape_typst_markup(s[2:].strip())}\n')
        elif s.startswith("## "):
            typ_lines.append(f'#pagebreak(weak: true)\n== {_escape_typst_markup(s[3:].strip())}\n')
        elif s.startswith("### "):
            typ_lines.append(f'=== {_escape_typst_markup(s[4:].strip())}\n')
        elif s.startswith("#### "):
            typ_lines.append(f'==== {_escape_typst_markup(s[5:].strip())}\n')
        else:
            typ_lines.append(_escape_typst_markup(s) + "\n")

    with tempfile.TemporaryDirectory(prefix="rocin-typst-") as tmp_dir:
        tmp_dir_path = Path(tmp_dir)
        tmp_typ = tmp_dir_path / "manuscript.typ"
        tmp_out = tmp_dir_path / f"output{out_path.suffix}"
        tmp_typ.write_text("\n".join(typ_lines), encoding="utf-8")
        try:
            res = subprocess.run(
                [
                    typst_bin,
                    "compile",
                    "--root",
                    str(tmp_dir_path.resolve()),
                    str(tmp_typ.resolve()),
                    str(tmp_out.resolve()),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if res.returncode != 0:
                raise RuntimeError(f"Typst compile failed: {res.stderr.strip()}")
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Typst compile timed out after 60 seconds.") from exc
        tmp_dest = out_path.parent / f".{out_path.name}.{os.getpid()}.tmp"
        shutil.copyfile(tmp_out, tmp_dest)
        try:
            os.replace(tmp_dest, out_path)
        except Exception:
            tmp_dest.unlink(missing_ok=True)
            raise


def _compile_with_pandoc(md_path: Path, out_path: Path) -> None:
    pandoc_bin = shutil.which("pandoc")
    if not pandoc_bin:
        raise RuntimeError(
            "Pandoc is not installed. Install it via `brew install pandoc` or compile to markdown/html."
        )
    try:
        res = subprocess.run(
            [
                pandoc_bin,
                "--sandbox",
                "-f",
                "markdown-raw_html-raw_tex-yaml_metadata_block",
                str(md_path.resolve()),
                "-o",
                str(out_path.resolve()),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Pandoc compile timed out after 60 seconds.") from exc
    if res.returncode != 0:
        raise RuntimeError(f"Pandoc compile failed: {res.stderr.strip()}")


def compile_manuscript(
    workspace: Workspace,
    fmt: str = "markdown",
    output_path: Path | None = None,
    title: str | None = None,
    author: str = "",
) -> Path:
    """Compile workspace Draft binder to markdown, html, pdf, docx, or epub."""
    norm_fmt = fmt.strip().lower()
    if norm_fmt == "md":
        norm_fmt = "markdown"
    if norm_fmt not in {"markdown", "html", "pdf", "docx", "epub"}:
        raise ValueError(f"Unsupported compile format '{fmt}'. Choose: markdown, html, pdf, docx, epub.")

    doc_title = title or workspace.name.replace("-", " ").replace("_", " ").title()
    md_text = build_compiled_markdown(workspace, title=doc_title, author=author or None)

    ext_map = {
        "markdown": ".md",
        "html": ".html",
        "pdf": ".pdf",
        "docx": ".docx",
        "epub": ".epub",
    }
    if output_path is None:
        ensure_no_symlink_components(workspace.exports_dir, workspace.base_dir, allow_root=False)
        workspace.exports_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        output_path = workspace.exports_dir / f"{slugify(doc_title)}-{stamp}{ext_map[norm_fmt]}"
        ensure_no_symlink_components(output_path, workspace.exports_dir, allow_root=False)
    else:
        output_path = output_path.expanduser()
        if output_path.is_symlink():
            raise ValueError(f"Refusing to compile through symlink: {output_path}")
        output_path.parent.mkdir(parents=True, exist_ok=True)

    if norm_fmt == "markdown":
        atomic_write_text(output_path, md_text)
        return output_path

    if norm_fmt == "html":
        html_text = markdown_to_smf_html(md_text, title=doc_title, author=author)
        atomic_write_text(output_path, html_text)
        return output_path

    if norm_fmt == "pdf" and shutil.which("typst"):
        _compile_with_typst(md_text, output_path, title=doc_title, author=author, root_dir=output_path.parent)
        return output_path

    if shutil.which("pandoc"):
        with tempfile.TemporaryDirectory(prefix="rocin-pandoc-") as tmp_dir:
            tmp_dir_path = Path(tmp_dir)
            tmp_md = tmp_dir_path / "manuscript.md"
            tmp_out = tmp_dir_path / f"output{output_path.suffix}"
            tmp_md.write_text(md_text, encoding="utf-8")
            _compile_with_pandoc(tmp_md, tmp_out)
            tmp_dest = output_path.parent / f".{output_path.name}.{os.getpid()}.tmp"
            shutil.copyfile(tmp_out, tmp_dest)
            try:
                os.replace(tmp_dest, output_path)
            except Exception:
                tmp_dest.unlink(missing_ok=True)
                raise
        return output_path

    hint = "brew install typst" if norm_fmt == "pdf" else "brew install pandoc"
    raise RuntimeError(
        f"Compiling to '{norm_fmt}' requires an external tool ({hint}). "
        "Built-in formats available right now: markdown, html."
    )
