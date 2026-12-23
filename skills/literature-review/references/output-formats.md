# Output formats and citation rules

Rendering, citation, and file-integrity mechanics for standalone reviews. For assessed assignments, `academic-writing`'s `check` stage owns rendering, word counts, and submission compliance.

## Output mode

- **Inline (default):** Write the review directly in the chat response using APA 7th edition plain text (`(Author, Year)`, `Author (Year)`, `(Author1, Year; Author2, Year)`) unless another style is requested.
- **File output:** Write files only when explicitly requested (`.tex`, `.bib`, `.docx`, PDF, export, or target path). For LaTeX, create `review.tex` and `references.bib` in the target project directory and use `\textcite{}` (narrative) and `\parencite{}` (parenthetical).

## LaTeX projects

Use `biblatex` with APA style unless another style is requested. Compile and extract text via `academic-writing`'s LaTeX pipeline: read its `references/latex-build.md` (from the host's skills directory or sibling repo folder) and follow its `latexmk` build and text-extraction workflow. If that reference is absent, stop and report the missing owner rather than running bare `xelatex`/`biber` chains.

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
  doi     = {10.xxxx/xxxxx},
}
```

Write `doi` bare: `biblatex-apa` prepends `https://doi.org/` automatically when it renders the reference, so a full URL in the field prints doubled.

## APA 7 webpage and blog title conventions

Reference-list titles of webpages, blogs, and standalone works use sentence case even when the original page uses title case (APA 7 §6.17): keep the words, capitalize only the first word, the first word after a colon, and proper nouns. Keep a brand's official lowercase site name lowercase in italics. After a bracketed prefix such as `[Updated]`, strict APA keeps the next word lowercase; capitalizing it is an acceptable variant. Prefer the live canonical URL over a dead-brand redirect.

## File-integrity checklist

Before returning file output, verify:

- Requested citation style is applied consistently, with DOIs included when available.
- Every cited work has a `.bib` entry with a stable citation key.
- LaTeX projects compile cleanly when a TeX toolchain is available.

For assessed assignments, return the artefact to `academic-writing` for its `check` stage.
