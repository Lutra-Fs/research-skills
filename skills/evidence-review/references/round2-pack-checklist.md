# Review after revision

Choose the pass purpose before preparing inputs:

| Purpose | Reviewer receives |
|---|---|
| Verify specified fixes | Revised artifact, relevant earlier findings, and affected criteria |
| Obtain a fresh independent assessment | Revised artifact and authoritative criteria, without prior verdicts or drafting rationale |

Use [review-jury.md](review-jury.md) for input revisions, isolated task projects, and hashes, and [artifact-audit.md](artifact-audit.md) for admission.

For a blind review, strip internal revision commentary that is not part of the assessed artifact while preserving actual submission content and authoritative dates; log what was excluded.

**Ground-truth pack hygiene:** Whenever a verified quote, count, or page locator enters the revised draft, add it to the ground-truth evidence file in the same edit — reviewers verify quotes against the pack, so a lagging evidence file turns a real quote into a false critical fabrication finding. Conversely, state in the review context when the ground-truth file is a working document: clarify that internal workflow labels (`provisional`, `pending`, `machine-matched`) are analyst bookkeeping rather than artifact claims, and that quoted reference-list titles are bibliographic rather than corpus evidence.

A targeted recheck can reuse relevant history; you MUST NOT describe it as blind, because prior-finding exposure invalidates blind-review claims.

Check changed claims and their mirrors across sections, references, tables, and conclusions. After any recount or counting-unit change (merging units, redefining buckets), sweep prose, abstracts, and tables for stale numbers from the old count. Add other probes only when relevant:

- fixes introduced defensive filler or unsupported new premises;
- categorical conclusions exceeded verified evidence bounds (a conditional self-critique stated as performed practice, one pole valuing another read as reciprocity, a corpus pattern stated as a field property, a purposive sample described as representative);
- newly added characterisations of outside prior literature were written from memory (survey studies framed for the opposite pole, predicted effects reported as observed, reliability renamed validity): characterise cited prior work only from local full text with verbatim fragments, or mark the sentence unverified until checked;
- polishing altered intended voice or an exemplar's plausible level;
- rubric language or constraints drifted across the revision.

Return evidence-located findings and whether requested fixes hold; size the report to scope and verify substantive completion directly.

## Re-scoring rounds

- **Pin the revision:** Score the current artifact revision and record its hash in the round's context file so reviewers and the ledger verify what was actually scored.
- **Interpret spread cleanly:** Reviewers shown earlier findings in a targeted recheck tend to score tighter (calibration, not regression). No pack carries prior numeric marks — targeted rechecks carry earlier findings only, and blind packs exclude prior findings ([review-jury.md](review-jury.md)). Report movement per criterion alongside totals.
- **Extract rubrics from source:** Pull rubric bands from the canonical assessment document (`pdftotext` the outline and locate the criteria table) rather than from memory of a sibling task. Where a rubric prints only the top band's numeric range, instruct reviewers to declare a working scale for lower bands.
- **Scope re-scoring:** Verify mechanical fixes (APA `and`/`&`, narrative-citation form, hyphenation) in-place; reserve fresh review rounds for contested or analytic changes.
- **Scripted batch edits:** When applying a fix list programmatically, run it as a non-fatal batch with a single write at the end, then grep for old strings — an abort mid-list discards earlier edits, and curly/straight quote mismatches are the top cause of missed replacements.
- **Provisional workflow language:** Keep `provisional` labels on machine-assisted counts in the working ledger until human confirmation completes, while stripping workflow-facing wording (`provisional`, `confirmation-pass`, `pending`) from the artifact itself (keep only the methodological limitation, e.g., single-pass counts may shift under independent recoding). When a strict seat's residual objection reduces to an unconfirmed input, surface the confirmation step as the blocker instead of iterating prose.
