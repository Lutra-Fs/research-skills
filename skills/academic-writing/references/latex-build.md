# LaTeX Build

Canonical LaTeX pipeline for assignment rendering and clean-text extraction. `academic-writing` owns this guide; `literature-review` reaches it by explicit file path.

```text
.tex --(.latexmkrc + latexmk)--> artifacts/build/<stem>.pdf --(latex_to_txt.py)--> <stem>.clean.txt
```

Resolve `<ACADEMIC_WRITING_ROOT>` to the loaded `academic-writing` skill directory and run commands from the LaTeX root (where `.tex` lives). Keep all build intermediates in `artifacts/build/`; a preview `.pdf` beside `.tex` is optional and never updated automatically by a build.

## Engine preference and compile

- **Default to `pdflatex`** (`assets/latexmkrc-pdflatex`, `$pdf_mode = 1`) for Latin-script text and standard packages.
- **Switch to `xelatex`** (`assets/latexmkrc-xelatex`, `$pdf_mode = 5`) only for CJK, custom system fonts, or `fontspec`. If CJK renders blank under `xelatex`, load `xeCJK` and set a CJK font (`\setCJKmainfont{Songti SC}`).
- Copy the matching template into the LaTeX root (plus `assets/biblatex-dm.cfg` whenever a `.bib` is used so undated web sources and edited books pass datamodel validation):

```bash
cp "<ACADEMIC_WRITING_ROOT>/assets/latexmkrc-pdflatex" .latexmkrc   # or latexmkrc-xelatex
cp "<ACADEMIC_WRITING_ROOT>/assets/biblatex-dm.cfg" .               # with a .bib
latexmk <draft>                                                     # $bibtex_use=2 runs biber automatically
```

Name `<draft>` explicitly when more than one `.tex` sits in the folder. Treat any non-zero exit as a failed build even when a PDF exists: a broken biber run or missing `.bib` still leaves a PDF with empty citations. Fix every `Biber warning:` in `artifacts/build/<stem>.blg` and rerun (`latexmk -C <draft>` forces a clean rebuild after `.bib` edits). If `latexmk` or the TeX engine is missing, report the missing dependency; install packages only when the user asks. After moving a project, verify `\addbibresource` and `\includegraphics` paths still resolve.

## Extract clean text

Run `python3 "<ACADEMIC_WRITING_ROOT>/scripts/latex_to_txt.py" --help` for flags (`--split`, `--sections`, `--force`, explicit paths). Requires `pdftotext` (poppler).

Non-obvious extraction gotchas to inspect after conversion:
- `--sections` uses plain `startswith` prefixes and **replaces** the built-in heading list, so keep `"References"` in it when using `--split`.
- `pdftotext` drops hyphens at every hyphenated line break (joining `state-of-` + `the-art` into `state-ofthe-art`) and inserts a space where a URL or DOI wraps across lines.
- Bare numeric page footers can remain in body text; a sudden word-count drop signals broken extraction.
- Only when no compiled PDF can be produced, `python3 "<ACADEMIC_WRITING_ROOT>/scripts/convert_legacy_tex.py"` gives a lossy `.tex` extraction (`[LOSSY LATEX SOURCE EXTRACTION: ...]`); you MUST NOT present its output as faithful PDF extraction.

## Appendix and bibliography hygiene

- After restructuring, reconcile every `Appendix` reference in the body against `\appendix` sections (stale labels still compile).
- Post-process Zotero BibTeX exports to strip `abstract`, `annotation` (can leak an ERIC number into references), `keywords`, `langid`, `file`, `urldate`, and `shorttitle`.

## APA 7 references

When an APA 7 rule is uncertain and a local APA 7th Edition Publication Manual PDF is available (check workspace `AGENTS.md`, memory/notes, or `$APA7_MANUAL_PDF`), jump via PDF bookmarks, read only the relevant pages, and cite the section number.

Use `article` + `\usepackage{csquotes}` + `\usepackage[backend=biber,style=apa,natbib=true]{biblatex}` for APA citations/references; use the `apa7` document class only when the brief requires full APA manuscript layout.

| Source | `.bib` entry | Rendered behaviour |
|---|---|---|
| Group author (AITSL, OECD) | `author = {{Full name}}`, `shortauthor = {ABBR}` | Full name on first citation & reference list; abbreviation after |
| Lecture slides | `@misc` with `note = {PowerPoint slides. <unit>, <institution>}` | Bracketed slide note after title |
| Web page or online news | `@online` with `date`, `organization`, `url` | Full date, site name, URL |
| Web page without a date | `@online` with `url` and no `date` field | `n.d.` as the year |
| Edited book | `@collection` with `editor` | `Family, F., & Family, F. (Eds.). (year). Title. Publisher` |

Write DOIs bare (`doi = {10.48550/arXiv.2603.27806}`); the style prepends `https://doi.org/`. Without datamodel validation, wrong entries fail silently (`latexmk` exits 0 while a conference paper's `publisher` without `editor` is dropped, or a missing cite key prints literally in parentheses). The `.latexmkrc` therefore runs biber with `--validate-datamodel --dieonwarning` against `biblatex-dm.cfg` (checking cited entries only, so `biber --tool` alone is insufficient). After a TeX Live upgrade, compile `assets/apa-entries-sample.tex` in a scratch folder to re-verify rendering (last checked on `biblatex-apa` 9.17 / `biber` 2.23).
