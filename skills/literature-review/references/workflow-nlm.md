# NLM-first research module

Load when the selected, usable corpus has 10+ sources (or a large supplied corpus) and cross-source retrieval is the primary coordination bottleneck. For assessed assignments, enter during `academic-writing`'s `plan` stage (once `brief` passes and the question/focus is set) and hand outputs back into `argument-map.md`.

## Ownership

- **`literature-review` (this module):** route choice, evidence strands, source selection and roles, corpus readiness, synthesis-question design, coverage/contradiction auditing, and evidence handoff.
- **`nlm-skill`:** NotebookLM auth/availability checks, CLI/MCP syntax, notebook/source operations, and NLM troubleshooting. Load `nlm-skill` before operating NotebookLM rather than duplicating NLM commands here.
- **`literature-cli` ([`fulltext.md`](../../literature-cli/references/fulltext.md)):** lawful full-text resolution, download, identity matching, and PDF validation.

## Entry criteria

- Research question and 2–4 evidence strands.
- Inclusion/exclusion and context constraints.
- Project workspace with `progress.md` for resumable decisions.
- No user refusal, local-only restriction, or unresolved upload constraint.
- For assignments: passed `brief` gate and recorded question in `academic-writing`.

Route smaller corpora directly: 3–5 sources → Direct full reading; 6–9 sources → Hybrid (deep-read anchors, matrix the rest per [`SKILL.md`](../SKILL.md) step 5).

## Corpus preparation

Search and screen per [`search.md`](search.md); upload only selected sources. Acquire full text via `literature-cli` first; use institutional fallback only when `acquire` returns `institutional_required`, `authentication_required`, `browser_required`, or no verified public full text.

Before uploading, remove irrelevant records, metadata landing pages where verified full text exists, weak commercial pages, author profile pages, unreadable/mismatched files, and duplicate copies. Deduplicate in order: stable ID (DOI, PMID/PMCID, ERIC ID, ISBN) → normalized bibliographic identity (title + authors + year + venue) → manual review of fuzzy matches. You MUST NOT delete or merge records on fuzzy similarity alone, because distinct works or editions can share near-identical titles.

Use `nlm-skill` to create or select one notebook, upload the clean corpus, confirm processing, and reconcile notebook sources against `<PROJECT>/literature.sqlite`. Treat `literature.sqlite` as authoritative for bibliographic identity (notebook titles and citation numbers are retrieval locators only). Record notebook ID and upload/removal/failure decisions in `progress.md`.

## Retrieval passes

Choose coverage angles per `evidence-review`'s `references/staged-synthesis.md` (use MECE for clean partitions; allow overlapping lenses when themes emerge):

1. **Evidence map:** sources by strand, method, context, limitation, role.
2. **Strand synthesis:** agreement/disagreement by method, population, and outcome.
3. **Adversarial retrieval:** null findings, implementation failures, equity concerns, contradictions, definition conflicts.
4. **Gap check:** missing direct evidence, weak links, claims requiring primary-text verification.

Save substantive outputs with query, date, notebook ID, and source mapping in project notes so NLM chat history is not the sole record.

## Audit, anchor deep read, and handoff

Build a coverage/contradiction table (`strand | strong evidence | support & context | counterevidence | gap & next action`). Reconcile NLM citations against `literature.sqlite`, collapsing repeated claims from one underlying study and distinguishing reviews from primary studies. Run additional searches only for concrete gaps.

Deep-read 3–5 `anchor` sources (covering centrality, quality, methodological diversity, local relevance, and disagreement) into reading records per [`evidence.md`](evidence.md). Verify every central claim, statistic, quotation + page, method description, causal/general claim, and disputed conclusion in the original PDF. Mark unavailable full text `[⚠️ abstract-only]` and restrict it to background framing (you MUST NOT rest a central, numerical, quoted, or contested claim on an abstract-only source, because abstracts omit methods and limitations).

Hand off candidate/selected/full-text/abstract-only counts, source-role and evidence-weight map, anchor records, coverage/contradiction table, strongest evidence and weakest link per strand, cautious-wording flags, unresolved gaps, and source-verified facts. For assignments, pass this handoff to `academic-writing`'s `plan` stage (`argument-map.md`) before drafting prose.

## Fallbacks

| Condition | Action |
|---|---|
| NLM unavailable or auth blocked | Switch to Hybrid/manual matrices; log lost corpus-level retrieval |
| User requires local-only | Keep corpus local; use Direct/Hybrid |
| Partial source processing failure | Retry or remove via `nlm-skill`; label partial-corpus queries |
| NLM answer lacks source citations | Re-query narrowly or verify directly in originals (you MUST NOT cite NLM itself, because RAG summaries are not primary sources) |
| Local fallback too large to verify | Narrow corpus, split question, or ask user about restoring NLM |
