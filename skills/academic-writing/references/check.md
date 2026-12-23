# Check: build and submission compliance

Render the file that will be submitted, pin its hash with `wlog.py build`, and verify compliance against that rendered candidate (never the editable source).

## Build and render

1. Render with the workspace's owner (`references/latex-build.md` for LaTeX; document skill for DOCX) using the required template or cover sheet; copy to a working file first when the author's source file is open/locked or newer.
2. Open the rendered file and inspect headings, tables, figures, formulas, references, and page breaks (DOCX text extraction flattens formulas and skips images, so judge those from the render).
3. Count words on the rendered file under the convention recorded in `requirements.md` (inclusions, exclusions, tolerance).
4. Run `wlog.py build <file> --words N --rendered` once visually inspected, or `--no-render "<why>"` when visual inspection could not run (caps `gate check` at `PASS WITH LIMITATION`). Earlier builds stay where workspace `AGENTS.md` files them.

## Compliance matrix

| Check | Required evidence | Result |
|---|---|---|
| Exact parts/headings/order | brief + template vs candidate | PASS/FAIL |
| Exact question, locked `brief terms`, and literal rubric placement directives satisfied; required themes, theory, local context, and critical analysis visible | brief + rubric vs candidate | PASS/FAIL |
| Word limits | rendered count using the stated counting convention | PASS/FAIL/AMBIGUOUS |
| Citation coverage & traceability: key claims carry adjacent citations, direct quotes carry page/paragraph locators, and in-text citations match the reference list bidirectionally | citation guide/rubric vs text/reference list | PASS/FAIL |
| Citation & reference formatting pass: dedicated check of commas, ampersands, `et al.`, work-title-only italics, full unclipped URLs, and alphabetical hanging-indent order (especially in manual/Word lists) | citation guide vs text/reference list | PASS/FAIL |
| File type and naming | submission instructions vs final files | PASS/FAIL |
| Cover sheet/declarations | required form/template vs package | PASS/FAIL/NA |
| AI disclosure closure: declared AI use specifies what AI did (e.g., drafting, editing, coding, data/image generation) and has a matching reference entry in the required style (unless the brief prescribes another format) | AI policy/template vs declaration + reference list | PASS/FAIL/NA |
| Required appendices/resources | brief/template vs package | PASS/FAIL/NA |
| Abstract-only dependence disclosed without claiming full-text verification | text vs evidence status record | PASS/FAIL/NA |
| Placeholders, internal notes, NotebookLM citation-number artifacts | final rendered artefact | PASS/FAIL |
| Post-edit claim and citation integrity (`NA` when no prose pass ran) | text diff vs `argument-map.md` and sources | PASS/FAIL/NA |
| Cross-file and arithmetic consistency: PDF/Word/data/appendices/reference list match the pinned dataset version, and every table/exemplar total, per-capita figure, or count adds up | rendered package + source data | PASS/FAIL |

For uncertain APA 7 citation or reference-list rules (any format, including Word and slides), if the user keeps a local copy of the APA 7th Edition Publication Manual PDF (check workspace `AGENTS.md`, memory/notes, or `$APA7_MANUAL_PDF`), locate the section via PDF bookmarks, read only the relevant pages, and cite the section number.

## Word-count rule

You MUST NOT estimate or fabricate a word count from LaTeX commands, hidden markup, or an incomplete extraction when the submitted artefact can be counted directly; mark genuine ambiguity instead. Check the full submission package before marking a required attachment missing.

## Pass and fail conditions

Fix hard failures. Submitting with an unmet hard requirement is an author decision: record the consequence and log `BLOCKED` until the author accepts it.

Fail this gate when a hard submission requirement remains unmet, a required file was skipped, or compliance was inferred from an editable source instead of the rendered package.

## Re-checking after manual edits

A `check` verdict applies only to the exact file state inspected. Whenever the draft has been hand-edited since the last pass (compare file mtime against the last audit), re-run mechanical checks — word count, spelling consistency, reference-list order, citation-reference match — because hand edits often revert normalised spellings and shift counts. Inspect the text diff and recheck any changed number, qualifier, or citation against its source (`references/review.md`). After any factual fix, run a **truth-surface sync**: grep every maintained source and generated surface (Markdown, LaTeX, data files, HTML/exports) for stale names, roles, dates, and citations.
