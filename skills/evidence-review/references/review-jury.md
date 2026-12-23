# Independent review jury

Use when several reviewers evaluate the same artifact or evidence pack, or when running post-revision verification rounds. The caller supplies domain criteria and required output shape.

## Freeze inputs and isolate workspaces

1. Assemble the protocol, artifact/pack, and required originals (summaries are insufficient when verification requires source text). Verify load-bearing facts, record unavailable evidence, and hash-deduplicate multi-file corpora per [../SKILL.md](../SKILL.md).
2. Write a manifest recording revision ID, input paths, SHA-256 hashes, expected reviewer slots, allowed sources/tools, and output paths.
3. Strip prior ranks, desired verdicts, prior numeric marks, and other reviewers' reports from blind-review inputs. Keep prior numeric marks out of every pack (a mark-free revision changelog may remain in targeted checks to focus on the delta without anchoring totals).

Keep common criteria and evidence hash-identical across reviewers. Put worker-specific output paths in the dispatch envelope outside the hashed core; build probe-specific briefs from one common hashed core with only the probe section differing.

Give each seat a fresh directory under the system temporary directory per [dispatch.md](dispatch.md). After admission, archive canonical reports, the input revision/manifest, and provenance in the main project before removing temporary directories. Disclose unresolved isolation limits (`cwd` alone does not block external tools or injected context). Scan returned reviews for out-of-pack memory leaks (`versus round N`, recalled prior scores) from tools with persistent local memory; disclose any found and weight that seat's findings over its totals.

## Launch, provenance, and calibration

Dispatch the concurrency-budgeted batch before waiting ([dispatch.md](dispatch.md)). Record reviewer slot, session ID, input revision, requested model, and observed model identity from receipts. Preserve canonical reports separately from transport receipts with one writer per output path.

Admit outputs via [artifact-audit.md](artifact-audit.md). A report is provisional until its producer finishes; panel completion requires expected slots admitted or explicitly reported missing. Apply the declared budget to retries and extra seats. You MUST NOT silently substitute or expand a panel, because undisclosed substitutions distort provenance and calibration. Label any outage replacement as a new seat with its own calibration rather than reading its score as movement on the lost seat's scale.

When you authored the merge or synthesis, you MUST NOT score it in-session as an independent verdict, because the author is an interested party; dispatch any mark or band judgment to an isolated seat on the same frozen pack and present it alongside the others.

## Reviewing revisions

Choose the pass purpose before preparing inputs and verify copied input hashes before launch and admission:

| Pass purpose | Reviewer receives | Rules |
|---|---|---|
| Targeted fix check | Revised artifact, relevant earlier findings (no prior numeric marks), affected criteria | Report per-criterion movement (expect tighter calibration, not regression); you MUST NOT label this pass blind, because prior-finding exposure invalidates blind claims |
| Fresh blind review | Revised artifact and authoritative criteria only (internal revision commentary stripped and logged) | Treat as independent assessment of the frozen revision |

- **No mixed revisions:** If a material factual error changes the pack after launch, mark the old revision and reports superseded, fix the source, and restart affected seats on one new revision. You MUST NOT mix revisions in one panel, because marks attach only to the frozen revision scored; label every score with its revision hash.
- **Scope re-scoring:** Verify mechanical fixes in place; reserve fresh rounds for contested or analytic changes. Treat later reviewers on an unchanged revision as supplementary sensitivity checks appended to the original decision.
- **Ground-truth pack sync:** Whenever a verified quote, count, or locator enters the revised draft, update the ground-truth evidence file in the same edit so reviewers do not flag valid additions as fabrications. Note working-document bookkeeping labels in the review brief, strip workflow-only labels (`provisional`, `pending`) from the final deliverable itself, and surface an unconfirmed input as the blocker instead of iterating prose when a residual objection reduces to it.
- **Revision-specific checks:** Sweep prose, abstracts, and tables for stale numbers after any recount or unit change. Check whether fixes introduced defensive filler, unsupported premises, over-broad conclusions beyond sample/evidence bounds, or memory-written characterisations of newly added literature (verify newly cited prior work against local full text).

## Specialised panel modes

- **Plan-level review (artifact not yet built):** Score predicted-if-built ranges with confidence, treating promised components as design sufficiency rather than present defects. Probe convergence illusion, mechanical grafting, unsupported citations, and buildability inside the remaining window.
- **Stance debate (strategic questions above defect fixes):** When deciding whether targeted patching suffices or structural redesign is needed, run a separate stance debate instead of a defect panel. Assign distinct stances (`restructure` / `targeted-repair` / `re-presentation`), require a headline verdict plus a written self-correction trigger, and keep verdicts separate from scored rounds.
- **Structure deconstruction:** When scored rounds converge without questioning architecture, map each section or paragraph's argumentative function, state the through-line in one sentence, surface structural strain points (buried ledes, orphaned setups, late-introduced findings), and rank 2–3 concrete alternatives.
- **Cold-read seat:** Whenever a jury predicts an external evaluator's score or grade on a submission-bound artifact, include one zero-context reader with no drafting rationale, target band, or prior rounds to test question-to-structure flow and undefined terms; if omitted, attach an explicit optimism caveat to numeric totals.

## Verification depth

- Use deterministic scripts for structured data, arithmetic, and repeated checks; matching hashes prove identical inputs, not factual truth.
- Cross-check convergent factual "passes" against authority documents reviewers did not receive (such as official feedback or rubrics); agreement proves shared inputs, not correctness.
- For disputed text or coding counts, recompute under tightened and loosened definitions: if the direction flips, withdraw the count as a dictionary artefact and keep the qualitative claim with anchor excerpts; otherwise state the generating rule and counting unit (e.g., mentions vs items/passages) explicitly at first use.
- Check reviewer improvement suggestions with the same evidence-directness test so style preferences do not revert verified fixes.
