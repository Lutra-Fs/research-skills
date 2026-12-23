# Output formats and citation rules

Rendering, citation, and file-integrity mechanics for standalone reviews. For assessed assignments, `academic-writing` owns `build` (rendering/word counts) and `check` (submission compliance).

## Output mode

- **Inline (default):** Write the review directly in the chat response using APA 7th edition plain text (`(Author, Year)`, `Author (Year)`, `(Author1, Year; Author2, Year)`) unless another style is requested.
- **File output:** Write files only when explicitly requested (`.tex`, `.bib`, `.docx`, PDF, export, or target path). For LaTeX, create `review.tex` and `references.bib` in the target project directory and use `\textcite{}` (narrative) and `\parencite{}` (parenthetical).

## LaTeX project template

Use `biblatex` with APA style unless another style is requested:

```latex
\documentclass[12pt, a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[style=apa, backend=biber]{biblatex}
\addbibresource{references.bib}

\usepackage{geometry}
\geometry{margin=1in}

\usepackage{csquotes}

\title{Literature Review: [Topic]}
\author{[Author]}
\date{\today}

\begin{document}
\maketitle

[Review body with \textcite{} and \parencite{} commands]

\printbibliography
\end{document}
```

Compile and extract text via `academic-writing`'s LaTeX pipeline: read `academic-writing`'s `references/latex-build.md` (from the host's skills directory or sibling repo folder) and use its `.latexmkrc` (`latexmk`) and `scripts/latex_to_txt.py`. If that reference is absent, stop and report the missing owner rather than running bare `xelatex`/`biber` chains.

## BibTeX entry format

Every cited paper requires a matching `.bib` entry:

```bibtex
@article{author2024,
  author  = {Last, First and Last2, First2},
  title   = {Paper Title},
  journal = {Journal Name},
  year    = {2024},
  volume  = {1},
  number  = {2},
  pages   = {1--15},
  doi     = {https://doi.org/10.xxxx/xxxxx},
}
```

## APA 7 webpage and blog title conventions

Reference-list titles of webpages, blogs, and standalone works use sentence case even when the original page uses title case (APA 7 §6.17): keep the words, capitalize only the first word, the first word after a colon, and proper nouns. Keep brand-official lowercase site names lowercase in italics (e.g. *dy/dan*). For bracketed prefixes like `[Updated] …`, strict APA lowercases what follows (`[Updated] will it hit the hoop?`), though capitalizing `Will` is an acceptable variant. Prefer live canonical URLs over dead-brand redirects (e.g. cite `classroom.amplify.com/activity/…` where `teacher.desmos.com/activitybuilder/custom/…` 301-redirects).

## File-integrity checklist

Before returning file output, verify:

- Requested citation style is applied consistently, with DOIs included when available.
- Every cited work has a `.bib` entry with a stable citation key.
- LaTeX projects compile cleanly when a TeX toolchain is available.

For assessed assignments, return the artefact to `academic-writing` for its `build` and `check` stages.
