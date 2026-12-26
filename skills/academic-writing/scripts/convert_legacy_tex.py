#!/usr/bin/env python3
"""Convert a LaTeX document to clean plain text.

Handles:
- Escaped chars (\\%, \\&, \\_, \\#, \\$, \\~) — converted BEFORE backslash removal
- itemize/enumerate environments → bullet/numbered lists
- tabularx/table environments → pipe-separated rows
- textbf/textit/section/subsection → plain text with separators
- cite commands → [key] placeholders
- Non-breaking spaces (~) → regular spaces
- Em-dashes (--) → en-dashes
- D\\&T → D&T

Usage:
    python3 convert_legacy_tex.py input.tex [output.txt]
    # If no output specified, writes to input.clean.txt
"""

import argparse
import re
import sys
from pathlib import Path


LOSSY_NOTICE = "[LOSSY LATEX SOURCE EXTRACTION: citations, macros and layout may be incomplete]"


def strip_comments(text: str) -> str:
    """A percent starts a comment only after an even number of backslashes."""
    lines = []
    for line in text.splitlines(keepends=True):
        for i, char in enumerate(line):
            if char != "%":
                continue
            j = i - 1
            while j >= 0 and line[j] == "\\":
                j -= 1
            if (i - 1 - j) % 2 == 0:
                line = line[:i] + ("\n" if line.endswith("\n") else "")
                break
        lines.append(line)
    return "".join(lines)


def convert(tex_path: str, out_path: str = None) -> tuple[str, int]:
    try:
        tex = Path(tex_path).read_text(encoding="utf-8")
    except OSError as exc:
        sys.exit(f"cannot read {tex_path}: {exc.strerror or exc}")
    except UnicodeDecodeError as exc:
        sys.exit(f"{tex_path} is not valid UTF-8 (byte {exc.start}: {exc.reason}); "
                 "re-encode it first, e.g. iconv -f latin1 -t utf-8")
    if out_path is None:
        out_path = str(Path(tex_path).with_suffix(".clean.txt"))

    # ── 1. Extract document body ──────────────────────────────
    doc = re.search(r"\\begin\{document\}(.*)\\end\{document\}", tex, re.DOTALL)
    if not doc:
        # No document env — use everything
        body = tex
    else:
        body = doc.group(1)

    # Cut at bibliography
    bib = body.find("\\printbibliography")
    if bib >= 0:
        body = body[:bib]

    # ── 2. Remove comments ────────────────────────────────────
    body = strip_comments(body)

    # ── 3. Escaped chars FIRST (before any backslash processing) ──
    body = body.replace(r"\%", "%")
    literal_amp = "\uf000"
    while literal_amp in body:
        literal_amp += "\uf000"
    body = body.replace(r"\&", literal_amp)
    body = body.replace(r"\_", "_")
    body = body.replace(r"\#", "#")
    body = body.replace(r"\$", "$")
    body = body.replace(r"\{", "(")
    body = body.replace(r"\}", ")")
    body = body.replace(r"\ldots", "...")
    body = body.replace(r"\dots", "...")

    # ── 4. itemize / enumerate ────────────────────────────────
    body = re.sub(r"\\begin\{itemize\}", "\n", body)
    body = re.sub(r"\\end\{itemize\}", "\n", body)
    body = re.sub(r"\\begin\{enumerate\}", "\n", body)
    body = re.sub(r"\\end\{enumerate\}", "\n", body)
    body = re.sub(r"\\item\s+", "\n  - ", body)

    # ── 5. Citations ──────────────────────────────────────────
    for cmd in ("textcite", "parencite", "citeyear", "citep", "citet", "cite"):
        # Optional arguments ([slide 11], [see][p. 5]) are dropped; the key stays.
        body = re.sub(r"\\" + cmd + r"(?:\[[^\]]*\]){0,2}\{([^}]*)\}", r"[\1]", body)

    # ── 6. Section headers ────────────────────────────────────
    body = re.sub(r"\\section\*\{([^}]*)\}", r"\n\n\1\n" + "=" * 60, body)
    body = re.sub(r"\\subsection\*\{([^}]*)\}", r"\n\n\1\n" + "=" * 50, body)
    body = re.sub(r"\\subsubsection\*\{([^}]*)\}", r"\n\n\1\n" + "-" * 40, body)
    body = re.sub(r"\\section\{([^}]*)\}", r"\n\n\1\n" + "=" * 60, body)
    body = re.sub(r"\\subsection\{([^}]*)\}", r"\n\n\1\n" + "=" * 50, body)
    body = re.sub(r"\\subsubsection\{([^}]*)\}", r"\n\n\1\n" + "-" * 40, body)

    # ── 7. Formatting commands ────────────────────────────────
    body = re.sub(r"\\textbf\{([^}]*)\}", r"\1", body)
    body = re.sub(r"\\textit\{([^}]*)\}", r"\1", body)
    body = re.sub(r"\\emph\{([^}]*)\}", r"\1", body)
    body = re.sub(r"\\underline\{([^}]*)\}", r"\1", body)
    body = re.sub(r"\\small", "", body)
    body = re.sub(r"\\large", "", body)
    body = re.sub(r"\\Large", "", body)
    body = re.sub(r"\\texttt\{([^}]*)\}", r"\1", body)

    # ── 8. Table environments ─────────────────────────────────
    # Remove table wrapper
    body = re.sub(r"\\begin\{table\}\[[^\]]*\]", "", body)
    body = re.sub(r"\\end\{table\}", "", body)
    # Remove tabularx begin (with column specs)
    # Column specs may nest braces (p{2.5cm}) and tabularx adds a width group.
    body = re.sub(r"\\begin\{tabularx?\}(?:\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})+", "", body)
    body = re.sub(r"\\end\{tabularx?\}", "", body)
    body = re.sub(r"\\end\{tabular\}", "", body)
    # Remove rules
    body = re.sub(r"\\toprule", "", body)
    body = re.sub(r"\\midrule", "", body)
    body = re.sub(r"\\bottomrule", "", body)
    # Convert & to pipe separator
    body = re.sub(r"\s*&\s*", "  |  ", body)

    # ── 9. Quotes ─────────────────────────────────────────────
    body = re.sub(r"``", '"', body)
    body = re.sub(r"''", '"', body)
    body = re.sub(r"`", "'", body)

    # ── 10. Structural commands ───────────────────────────────
    body = re.sub(r"\\medskip\s*", "", body)
    body = re.sub(r"\\smallskip\s*", "", body)
    body = re.sub(r"\\bigskip\s*", "", body)
    body = re.sub(r"\\centering\s*", "", body)
    body = re.sub(r"\\noindent\s*", "", body)
    body = re.sub(r"\\(?:thispagestyle|pagestyle|pagenumbering)\{[^}]*\}", "", body)
    body = re.sub(r"\\vspace\{[^}]*\}", "", body)
    body = re.sub(r"\\vspace\*", "", body)
    body = re.sub(r"\\hspace\{[^}]*\}", "", body)
    body = re.sub(r"\\hfill\s*", "", body)
    body = re.sub(r"\\newpage\s*", "\n", body)
    body = re.sub(r"\\pagebreak\s*", "\n", body)
    body = re.sub(r"\\clearpage\s*", "\n", body)
    body = re.sub(r"\\linebreak\s*", "\n", body)

    # ── 11. Line break commands ───────────────────────────────
    # \\\\[opt] or \\\\ → newline
    body = re.sub(r"\\\\(\[[^\]]*\])?", "\n", body)

    # ── 12. Non-breaking spaces ───────────────────────────────
    body = body.replace("~", " ")
    body = body.replace(r"\~", " ")

    # ── 13. Remaining \command{content} → content ─────────────
    body = re.sub(r"\\[a-zA-Z@]+\{([^}]*)\}", r"\1", body)
    # Remaining \command[opt]{...} → remove
    body = re.sub(r"\\[a-zA-Z@]+\[[^\]]*\](\{[^}]*\})?", "", body)
    # Remaining bare \command
    body = re.sub(r"\\[a-zA-Z@]+", "", body)

    # ── 14. Braces ────────────────────────────────────────────
    body = re.sub(r"[{}]", "", body)

    # ── 15. Final catch-all: remove any remaining lone backslashes ──
    # This handles edge cases from \%, \%, and table row terminators
    body = body.replace("\\", "")

    # ── 16. Fix em/en dashes ──────────────────────────────────
    body = body.replace("---", "—")
    body = body.replace("--", "–")

    # ── 17. Artifact cleanup ──────────────────────────────────
    # Column spec leftovers (p{2.5cm} etc)
    body = re.sub(
        r"^\s*[pPbBmMxXcClLrR]\{?\d[\d.]*\w*\}?\s*"
        r"(?:[pPbBmMxXcClLrR]\{?\d[\d.]*\w*\}?\s*)*$",
        "", body, flags=re.MULTILINE
    )
    # Font size params
    body = re.sub(r"\[[\d.]+(?:em|pt|mm|cm|ex)\]", "", body)
    # Lone "table" or "center" lines
    body = re.sub(r"^\s*table\s*$", "", body, flags=re.MULTILINE)
    body = re.sub(r"^\s*center\s*$", "", body, flags=re.MULTILINE)
    # Empty quote pairs
    body = re.sub(r'^\s*["\']{2}\s*$', "", body, flags=re.MULTILINE)

    # ── 18. Whitespace normalization ──────────────────────────
    body = re.sub(r"[ \t]+", " ", body)  # collapse spaces
    body = re.sub(r" +\n", "\n", body)    # trailing spaces
    body = re.sub(r"\n{3,}", "\n\n", body) # max 2 blank lines
    body = body.strip()

    # ── 19. Final validation ──────────────────────────────────
    # Count remaining backslashes
    backslash_count = body.count("\\")

    body = body.replace(literal_amp, "&")
    body = LOSSY_NOTICE + "\n\n" + body
    try:
        Path(out_path).write_text(body, encoding="utf-8")
    except OSError as exc:
        sys.exit(f"cannot write {out_path}: {exc.strerror or exc}")
    return body, backslash_count


def main():
    parser = argparse.ArgumentParser(
        prog="convert_legacy_tex.py",
        description="Convert a LaTeX document to clean plain text (lossy source fallback; "
                     "only use when no compiled PDF can be produced).",
    )
    parser.add_argument("tex", help="LaTeX source file")
    parser.add_argument("output", nargs="?", help="output .txt (default: <tex-stem>.clean.txt)")
    args = parser.parse_args()

    tex_path = args.tex
    out_path = args.output

    body, bs_count = convert(tex_path, out_path)

    out_name = out_path or str(Path(tex_path).with_suffix(".clean.txt"))
    words = len(body.split())
    lines = len(body.splitlines())

    print("Warning: lossy LaTeX-source fallback; inspect against the rendered PDF.",
          file=sys.stderr)
    print(f"Written: {out_name}")
    print(f"   Words: {words}, Lines: {lines}")
    if bs_count > 0:
        print(f"   ⚠️  {bs_count} backslash(es) remaining — may need manual check")
    else:
        print("   No remaining backslashes; this does not establish faithful extraction.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
