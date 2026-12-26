#!/usr/bin/env python3
"""Convert a compiled LaTeX PDF into clean plain text.

Method: pdftotext extraction + post-processing. This works on the rendered PDF,
so citations, tables, and formatting are already final — no fragile LaTeX-source
parsing. This supersedes the legacy regex-based converter.

Pipeline: .tex --(.latexmkrc + latexmk)--> .pdf --(this script)--> clean .txt

Usage:
    # Auto-find: looks for artifacts/build/*.pdf, then *.pdf in cwd
    python3 latex_to_txt.py

    # Explicit PDF
    python3 latex_to_txt.py path/to/draft.pdf

    # Custom output path (default: <pdf-stem>.clean.txt beside the PDF)
    python3 latex_to_txt.py draft.pdf out.txt

    # Force overwrite even if content is unchanged
    python3 latex_to_txt.py --force

    # Split body and references into two files (body.txt + full.txt)
    python3 latex_to_txt.py --split

    # Custom section-heading prefixes for paragraph separation during line merging.
    # Repeat the flag or comma-separate; either form REPLACES the built-in heading list.
    python3 latex_to_txt.py --sections "Part A:,Part B:,References,Appendix" draft.pdf
    python3 latex_to_txt.py draft.pdf --sections "Part A:" --sections "Part B:"

Outputs a single <stem>.clean.txt by default. With --split, writes
<stem>.clean.body.txt (text up to References) and <stem>.clean.full.txt
(body + references) instead of <stem>.clean.txt.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

# Common section markers auto-detected when --split is used without --sections.
# These match the rendered heading text in typical university assignment PDFs.
DEFAULT_SECTION_MARKERS = [
    "Part A:",
    "Part B:",
    "Part C:",
    "Part D:",
    "Appendix",
    "Appendices",
    "References",
    "Reference List",
    "Bibliography",
]

# A visible hyphen joins the next line only when it ends a word fragment
# ("state-of-" + "the-art"), never a spaced dash ("list -" + "second").
_SPLIT_WORD = re.compile(r"[A-Za-z0-9]-$")


def read_pdf(pdf_path: Path) -> str:
    """Extract text from PDF using pdftotext (no -layout, so text reflows)."""
    try:
        result = subprocess.run(
            ["pdftotext", str(pdf_path), "-"],
            capture_output=True, check=False,
            encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        raise SystemExit(
            "pdftotext not found. Install poppler: brew install poppler"
        )
    if result.returncode:
        detail = " ".join((result.stderr or "").split())[:300]
        raise SystemExit(
            f"pdftotext failed on {pdf_path} (exit {result.returncode})"
            + (f": {detail}" if detail else "")
        )
    return result.stdout


def clean_artifacts(text: str) -> str:
    """Clean up pdftotext extraction noise (form feeds, page headers/footers)."""
    # Form feed -> newline
    text = text.replace("\x0c", "\n")
    # Remove only explicit page labels. A bare number may be body/table data.
    text = re.sub(r"^[ \t]*Page \d+(?:[ \t]+of[ \t]+\d+)?[ \t]*$",
                  "", text, flags=re.IGNORECASE | re.MULTILINE)
    # Collapse 3+ blank lines to 2
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def merge_broken_lines(text: str, section_markers: list[str] | None = None) -> str:
    """Merge pdftotext line breaks while preserving paragraph boundaries.

    Heuristic: a line ending with a sentence terminator (.!?:;)) whose next
    non-blank line starts uppercase = paragraph break. Section markers are
    always their own paragraph. Soft-hyphen line wraps are joined. A visible
    hyphen joins the next line only when it ends a word fragment (the character
    before it is alphanumeric: "state-of-" + "the-art" -> "state-of-the-art");
    a spaced dash ("list -" + "second") keeps its space, and other visible
    hyphens are preserved because they may be part of a compound word.
    """
    markers = section_markers or []
    lines = [line.strip() for line in text.split("\n")]

    paragraphs: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            paragraphs.append(" ".join(buf))
            buf.clear()

    for i, line in enumerate(lines):
        if not line:
            flush()
            continue

        is_header = any(line.startswith(m) for m in markers)
        if is_header:
            flush()
            paragraphs.append(line)
            continue

        if buf and buf[-1].endswith("\u00ad"):
            buf[-1] = buf[-1][:-1] + line
        elif buf and _SPLIT_WORD.search(buf[-1]) and line[0].isalpha():
            buf[-1] += line
        else:
            buf.append(line)

        # Look ahead: sentence terminator + next line uppercase -> paragraph end
        if line and line[-1] in ".!?:;)":
            j = i + 1
            while j < len(lines) and not lines[j]:
                j += 1
            if j < len(lines) and lines[j] and lines[j][0].isupper():
                flush()

    flush()

    # Post-process each paragraph
    result: list[str] = []
    for para in paragraphs:
        # Collapse runs of spaces
        para = re.sub(r"  +", " ", para)
        result.append(para.strip())

    return "\n\n".join(result)


def split_references(text: str) -> tuple[str, str]:
    """Split merged text into (body, references).

    Looks for a References/Bibliography heading at the start of a paragraph.
    Returns body and references (references may be empty).
    """
    # Find a paragraph that is (close to) a References heading
    for marker in ("References", "Reference List", "Bibliography"):
        # Match a paragraph that is just the heading, or starts with it
        pattern = rf"(?:^|\n\n){re.escape(marker)}\s*\n"
        m = re.search(pattern, text)
        if m:
            split_at = m.start()
            # Trim leading newlines from the body we keep
            body = text[:split_at].rstrip() + "\n"
            refs = text[m.start():].strip() + "\n"
            return body, refs
    return text.strip() + "\n", ""


def find_pdf(explicit: str | None) -> Path:
    """Locate the PDF to convert: explicit arg, then artifacts/build/, then cwd."""
    if explicit:
        p = Path(explicit).expanduser()
        if not p.exists():
            raise SystemExit(f"PDF not found: {p}")
        return p

    cwd = Path.cwd()
    # 1. latexmk output location (per .latexmkrc convention)
    build = cwd / "artifacts" / "build"
    if build.is_dir():
        pdfs = sorted(build.glob("*.pdf"))
        if len(pdfs) == 1:
            return pdfs[0]
        if len(pdfs) > 1:
            raise SystemExit(
                f"Multiple PDFs in {build}: {[p.name for p in pdfs]}. Specify one."
            )

    # 2. Any PDF in cwd
    pdfs = sorted(cwd.glob("*.pdf"))
    if len(pdfs) == 1:
        return pdfs[0]
    if len(pdfs) > 1:
        raise SystemExit(
            f"Multiple PDFs in {cwd}: {[p.name for p in pdfs]}. Specify one."
        )

    raise SystemExit(
        "No PDF found. Compile first (latexmk), or pass a PDF path explicitly."
    )


def write_if_changed(out_path: Path, content: str, force: bool) -> bool:
    """Write only if content differs or force is set. Returns True if written."""
    if not force and out_path.exists() and out_path.read_text(encoding="utf-8") == content:
        return False
    out_path.write_text(content, encoding="utf-8")
    return True


def section_markers(values: list[str] | None) -> list[str]:
    """Flatten repeated --sections flags and comma-separated prefixes into one list.

    None means the flag was not given, so the built-in markers apply; an explicit
    but empty value yields no markers (the flag always replaces the built-ins).
    """
    if values is None:
        return DEFAULT_SECTION_MARKERS
    markers: list[str] = []
    for value in values:
        for prefix in value.split(","):
            prefix = prefix.strip()
            if prefix:
                markers.append(prefix)
    return markers


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert a compiled LaTeX PDF to clean plain text."
    )
    parser.add_argument("pdf", nargs="?", help="PDF path (default: auto-find)")
    parser.add_argument("output", nargs="?", help="Output .txt (default: <stem>.clean.txt)")
    parser.add_argument("--force", action="store_true", help="Overwrite even if unchanged")
    parser.add_argument("--split", action="store_true",
                        help="Write <stem>.clean.body.txt and .full.txt instead of .clean.txt")
    parser.add_argument("--sections", action="append", default=None, metavar="PREFIX[,PREFIX...]",
                        help="Section-heading prefix kept as a standalone paragraph; repeat the flag "
                             "or comma-separate several prefixes. Replaces the built-in heading list")
    args = parser.parse_args()

    pdf = find_pdf(args.pdf)
    markers = section_markers(args.sections)

    # Extract + post-process
    raw = read_pdf(pdf)
    cleaned = clean_artifacts(raw)
    merged = merge_broken_lines(cleaned, markers)

    stem = pdf.stem
    out_full = Path(args.output) if args.output else pdf.with_name(f"{stem}.clean.txt")

    if args.split:
        body, refs = split_references(merged)
        out_body = out_full.with_suffix("").with_suffix(".body.txt") \
            if args.output else pdf.with_name(f"{stem}.clean.body.txt")
        out_full = pdf.with_name(f"{stem}.clean.full.txt") if not args.output else out_full

        for label, path, content in (("body", out_body, body), ("full", out_full, body + ("\n\n" + refs if refs else ""))):
            wrote = write_if_changed(path, content, args.force)
            print(f"{label}: {'updated' if wrote else 'unchanged'} -> {path} ({len(content.split())} words)")
    else:
        wrote = write_if_changed(out_full, merged, args.force)
        words = len(merged.split())
        print(f"{'updated' if wrote else 'unchanged'} -> {out_full} ({words} words)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
