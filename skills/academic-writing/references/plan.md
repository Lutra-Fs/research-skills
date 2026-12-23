# Plan: question, evidence, and argument calibration

Run after `brief` and before `draft`. Populate `argument-map.md` from `assets/argument-map-template.md` through three ordered steps: settle question & focus → gather verified evidence & bibliography → calibrate claims & budgets. Stop with `wlog.py wait --block` whenever an undelegated choice (RQ, stance, anchor case) belongs to the author.

## 1. Frame question and focus

For choosing one RQ across multiple supplied datasets, also read `references/question-multi-dataset.md`.

- Separate candidate options, feasibility checks, and author/group choice; record the chosen question/thesis, mapped matrix rows, required evidence types, and confirmed focus in `argument-map.md`.
- Test answerability and pre-committed stance against the real corpus/dataset within the word budget; reframe thin critical-review intersections as two evidence-supported strands meeting in implications (education essays take one theoretical backbone with other theories as tools).
- **Focus alignment:** An approved RQ is necessary but not sufficient. On a secondary dataset or non-default framing, confirm the marker's expected focus early, and treat prior feedback like `"link to RQ unclear"` as a focus-alignment risk.
- Route discipline-specific practice artifacts (e.g., lesson plans) to the relevant domain skill and institution guide.

## 2. Gather evidence, data, and bibliography

- Turn rubric-backed question parts into evidence strands (excluding design/presentation criteria), check existing verified sources first, and delegate screening/full-text to `literature-review` (read its `SKILL.md` directly since it is manual) and `literature-cli`.
- Log corpus state, source roles, weights, transfer limits, full-text status, and counterevidence into `argument-map.md`.
- For data tasks, pin the exact dataset file version, variables/excerpts, and computation; match source distribution and log generation for permitted synthetic data.
- Export the bibliography once from the reference manager (post-process per `references/latex-build.md`, or fall back to `literature-cli` JSONL with `PASS WITH LIMITATION`); derive any split section exports from that same verified corpus and exclude uncited/unread items.
- Keep evidence boundaries intact: NotebookLM syntheses feed argument calibration (never draft prose); `abstract-only` sources carry background only; absence from Crossref, DataCite, or DOAJ does not by itself invalidate a resolvable article; reserve practice frameworks (e.g., AITSL) for implications when justification requires peer-reviewed journals.

## 3. Calibrate argument

### Claim strength and scope
- **Observational designs → association wording.** Reserve causal claims for justified causal designs.
- **Keep scope at the measured level.** Distinguish a task-level gain from broader learning, workload, equity, or policy outcomes.
- **Separate feasibility, acceptability, and efficacy.** Each requires its own evidence.
- **Separate named-model evidence from component evidence.** Report evidence for a named theory or model separately from evidence for its underlying practices or mechanisms; treat neither as proving or refuting the other.
- **State evidence gaps precisely.** Distinguish an unstudied question from evidence of no effect; state what sources leave silent and you MUST NOT present an inference as a finding.
- **Preserve local boundaries.** Keep jurisdiction, population, discipline, age, and implementation conditions visible.
- **Pair significance with magnitude.** Report effect size and uncertainty alongside statistical significance when available.
- **Preserve review corpus limits.** You MUST NOT present a review conclusion as universally current when its search dates or included contexts are narrow, because reviews inherit their corpus boundaries.

### Sources, bridges, and counterevidence
- **Match source subfield and paragraph claim.** Back each claim with a source from the subfield that owns that claim type; cut merely related citations.
- **Handle conflicting sources explicitly.** Keep credible counterevidence that bears on the claim: concede and reply, or narrow the claim to fit it. Where the section compares positions, present each on its own evidence. Cut a source only when it is off-topic.
- **Ground bridges and inferences.** Anchor any subset or bridge relation (e.g., general category to specific practice) in the source's own text; otherwise narrow the claim. Back every inference sentence ("therefore", "this suggests", "may result in") with a citation within one sentence or mark it explicitly as the review's own inference.
- **Keep literature shares proportional and contextualised.** After correcting an imbalance, verify the analysis has not swung to the opposite pole. Proportion each literature's space to how well it is tested in the target setting, mark design proposals and preprints as possibilities, contextualise older evidence ("best read as evidence about X") before noting limits, and prefer realised data over expired projections.
- **Verify NotebookLM syntheses against originals.** Treat NotebookLM output as a retrieval aid and verify every central, numerical, quoted, ambiguous, or disputed claim in the underlying source.

### Theory and section structure
- **Develop lean, originator-attributed theory.** Develop a small set of core concepts deeply, folding satellite concepts into them unless the brief prescribes a full list. Attribute each concept to its originator (citing later readings as applications), and label a framework by name only when citing its theorist.
- **Use discipline context as an evidence layer.** When connecting to a specific discipline or practice setting, keep the main question central and apply theory only where the evidence holds.
- **Assign distinct roles to explanatory theory and action frameworks.** When a task asks both to explain a case and to propose interventions, use explanatory theories for the mechanism and an implementation or instructional framework to organise the response, unless the brief assigns one framework to both roles.
- **Organise by argument function and RQ categories.** Give each paragraph one distinct job (definition, pattern, contrast, mechanism, qualification, counterargument, implication, or decision) so sections advance distinct mechanisms. For RQ-driven reviews and reports (outside requested annotated bibliographies), organise sections by the RQ's analytic categories so subheadings read as an argument map and each paragraph's opener names which part of the RQ it serves.
- **Lead critical analysis with judgment and design impact.** Compare sources, state a judgment, and apply it to the design; consolidate recurring corpus limitations into a concise closing statement unless the rubric requires per-paragraph critique.

## Calibration-pack integrity

Treat `argument-map.md` as a claim artifact: re-verify every number, statistic, quotation fragment, and author/venue fact against originals before reusing it downstream, and update the map whenever a draft correction drops a figure or fixes metadata. To stress-test a high-stakes pack with independent whole-draft alternatives, follow `references/delegated-drafting.md`.

## Gate

Pass when one corpus-tested question/thesis with confirmed focus is recorded, central/contested claims rest on full-text subfield-matched grounded evidence with originator-attributed concepts and one exported bibliography, causal/scope claims are calibrated, RQ/criterion paragraph budgets fit the word limit, and critical analysis engages real tension or counterevidence.
