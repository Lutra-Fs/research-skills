# Independent review jury

Use when several reviewers evaluate the same artifact or evidence pack. The caller supplies domain criteria and required report shape.

## Freeze the review inputs

1. Assemble the protocol, artifact/pack, and required source assets. Verify load-bearing facts, record unavailable evidence before launch, and hash-deduplicate multi-file corpora per [../SKILL.md](../SKILL.md).
2. Create a manifest recording revision, input paths, SHA-256 hashes, expected reviewer slots, allowed sources/tools, and output paths.
3. Strip prior ranks, desired verdicts, prior numeric marks, and other reviewers' reports from blind-review inputs. A targeted fix check may include earlier findings per [round2-pack-checklist.md](round2-pack-checklist.md), and a mark-free revision changelog (what changed and why) may stay in the pack to focus on the delta without anchoring totals. Keep prior numeric marks out of every pack.

Keep common criteria and evidence identical across reviewers. Declare complementary lenses in the common protocol and place worker-specific output paths in the dispatch envelope outside the hashed core. Build probe-specific briefs from one common hashed core with only the probe section differing per reviewer, and verify copied packs hash-identical before launch.

## Plan-level review (artifact not yet built)

When reviewing a plan or blueprint, score predicted-if-built performance with ranges and confidence, treating promised components as unverified design sufficiency rather than present defects. Prime the panel to attack the synthesis layer: convergence illusion (generators sharing a blind spot), mechanical grafting without coherence, and citation claims exceeding registry rows. Weight buildability heavily — a design that cannot be built inside the remaining window is a present-tense defect regardless of rubric fit.

- **Stance debate (strategic questions above the defect layer):** When asking whether patching can cross a grade boundary or whether the cap is structural, dispatch a separate stance debate instead of a defect-review panel. Assign each seat a named position (`restructure` / `targeted-repair` / `re-presentation`), require a direct verdict on the headline question plus a written self-correction trigger for when that stance fails, and keep verdicts separate from scored panels. Convergence across opposed stances is strong evidence; divergence localizes the decisive factual claim.
- **Structure deconstruction:** When scored rounds converge without questioning architecture, dispatch a budget-neutral deconstruction constrained to structural facts (unmarked sections, lettered headings): each seat maps every paragraph's argumentative function, states the through-line in one sentence, lists strain points (buried ledes, orphaned setups, equal billing for unequal findings, Discussion reporting results omitted from Results, restating conclusions), proposes 2–3 honestly ranked alternatives (defending the current structure if best), and returns a verdict. Recompute counts under the declared unit before re-embedding relocated evidence so mislabeled denominators (mentions vs passages) do not migrate silently.

## Isolated task projects

Create a fresh directory per independent reviewer/session under the system temporary directory (for example, `mktemp -d`), outside the main project tree unless the user specifies otherwise. Include only declared inputs and an output area, pass that directory as the subagent's `cwd`, and copy required PDFs, datasets, and source assets (summaries are insufficient when verification needs originals).

After admission, save canonical reports, the input revision/manifest, and provenance in the main project's review records (preserving frozen inputs when needed for reproduction) and keep collected records out of active reviewers' inputs. Remove temporary directories only after sessions end and records are retained.

Use a fresh session for blind stages, excluding shared memory, prior verdicts, and undeclared retrieval using integration-supported controls where available. Disclose unresolved isolation limits (a separate `cwd` organizes inputs without restricting tools, absolute paths, or injected context). Because vendor CLIs with persistent local memory can recall earlier rounds even in fresh sessions, scan every returned review for out-of-pack references (`versus round N`, prior scores); disclose any found as an independence limitation and weight that seat's findings over its totals.

For code review, the declared input project may be a repository snapshot; keep edits outside a review-only scope.

## Launch and preserve provenance

Record reviewer slot, task/session ID, input revision, requested model, and observed model evidence from dispatch receipts and thread records rather than model self-description; distinguish verified identity from unresolved aliases and count underlying models rather than wrappers when claiming cross-model review.

Dispatch the current independent batch before waiting. Preserve canonical reports separately from transport receipts with one writer per output path (a worker-written report or complete dispatch output saved with its receipt can be canonical), keeping extraction provenance on conversion.

Admit outputs via [artifact-audit.md](artifact-audit.md). A report is provisional until its producer finishes; panel completion requires expected slots admitted or explicitly reported missing. Apply the declared budget to retries and additional reviewers; you MUST NOT silently substitute or expand a panel, because undisclosed substitutions alter panel provenance and calibration. Label any mid-panel replacement (after quota exhaustion or outage) as a new seat with its own declared calibration, never reading its total as movement on the lost seat's scale (a strict-briefed substitute returns systematically lower totals that do not measure trajectory).

When you authored the merge or synthesis, you MUST NOT score it in-session as an independent verdict, because the author is an interested party; dispatch any band or mark judgment to an isolated subagent on the same frozen pack and present it as one seat beside the others.

## Revisions and supplementary evidence

Verify copied input hashes before launch and admission. If a material factual error changes the pack after launch, preserve and mark the old revision and reports superseded, fix the source artifact, and restart the affected panel on one new revision with fresh sessions. You MUST NOT mix revisions as one panel, because marks attach only to the frozen revision scored; label every score with its revision, never presenting stale marks as verdicts on repaired text.

Keep post-freeze coordinator source checks separate (revise the pack if they materially change evaluated facts; otherwise use them transparently to resolve factual disputes). Treat later reviewers on an unchanged revision as supplementary sensitivity checks: preserve the original decision and append new evidence and impact. A material verified error, new evidence, or changed user priority can justify a new adjudication revision; classify disagreements via [../SKILL.md](../SKILL.md).

## Verification depth

- **Contract and scripts:** Check the actual artifact against its declared contract, using deterministic scripts for structured data, calculations, or fragile repeated checks. Matching hashes prove equal inputs rather than factual correctness; repeating a validator never replaces source checks.
- **Out-of-pack cross-checks:** Verify numeric or factual "passes" against authority documents reviewers did not receive (such as marker feedback); reviewer convergence proves shared inputs, not correctness.
- **Registry fabrication checks:** Before upholding a "not found in registry" accusation, check identity-tolerant surname-comma patterns per [generative-jury.md](generative-jury.md).
- **Quantified text-analysis disputes:** Recompute disputed counts, shares, or rarity claims under explicitly tightened and loosened definitions. If claim direction flips, withdraw the number as a dictionary artefact and keep the qualitative claim with anchor passages. When a number survives both definitions, state its term lists or generating rule in Methods at first use so strict seats can reproduce it.
- **Interview-corpus lexical audits:** Normalize apostrophes per [artifact-audit.md](artifact-audit.md); check interviewer-turn contamination row by row (reporting where each hit lands inside the turn); verify directional side-claims unit by unit; report containment (every minority row carrying the majority marker) alongside marginals; match short surnames (`Tan`, `Lu`) with word boundaries; state whether counts measure mentions or units (two peer mentions in one passage = 2 mentions, 1 passage); check whether named concentration items exhaust the denominator (say `all N` rather than implying an empty remainder); and grep the artifact's own quoted exemplars under the declared dictionary before accepting an "N units lack feature" count.
- **Ground-truth pack sync:** Update the ground-truth evidence file in the same edit as the artifact and brief panels on working-document labels per [round2-pack-checklist.md](round2-pack-checklist.md).
- **Reviewer suggestions:** Apply the same evidence-directness test to improvement suggestions so a reviewer preference does not revert a verified fix.

## Cold-read seat for submission-bound artifacts

Add one zero-context cold-read seat whenever the jury predicts a human marker's grade on a submission-bound artifact: give it no drafting rationale, desired grade, or prior rounds, and ask it to restate the research question, each section's function, subheading-to-question mapping, and undefined terms. Panels without a cold-read seat over-index on micro-integrity and miss argument-flow failures; when omitted, attach an explicit optimism caveat to every numeric total the panel returns.
