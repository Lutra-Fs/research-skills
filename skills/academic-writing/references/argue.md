# Argue: argument calibration

Run after evidence synthesis and before drafting. Populate `argument-map.md` from `assets/argument-map-template.md` (calibration record + claim-to-evidence map with per-paragraph function, RQ/criterion link, sources, qualifiers, and word budgets).

## Calibration rules

- **Observational designs → association wording.** Reserve causal claims for justified causal designs.
- **Keep scope at the measured level.** Distinguish a task-level gain from broader learning, workload, equity, or policy outcomes.
- **Separate feasibility, acceptability, and efficacy.** Each requires its own evidence.
- **Separate named-model evidence from component evidence.** Report evidence for a named theory or model separately from evidence for its underlying practices or mechanisms; treat neither as proving or refuting the other.
- **State evidence gaps precisely.** Distinguish an unstudied question from evidence of no effect; state what sources leave silent and you MUST NOT present an inference as a finding.
- **Preserve local boundaries.** Keep jurisdiction, population, discipline, age, and implementation conditions visible.
- **Pair significance with magnitude.** Report effect size and uncertainty alongside statistical significance when available.
- **Preserve review corpus limits.** You MUST NOT present a review conclusion as universally current when its search dates or included contexts are narrow, because reviews inherit their corpus boundaries.
- **Match source subfield and paragraph claim.** Back each claim with a source from the subfield that owns that claim type; cut merely related citations.
- **Handle conflicting sources explicitly.** Keep credible counterevidence that bears on the claim: concede and reply, or narrow the claim to fit it. Where the section compares positions, present each on its own evidence. Cut a source only when it is off-topic.
- **Ground bridges and inferences.** Anchor any subset or bridge relation (e.g., general category to specific practice) in the source's own text; otherwise narrow the claim. Back every inference sentence ("therefore", "this suggests", "may result in") with a citation within one sentence or mark it explicitly as the review's own inference.
- **Keep literature shares proportional and contextualised.** After correcting an imbalance, verify the analysis has not swung to the opposite pole. Proportion each literature's space to how well it is tested in the target setting, mark design proposals and preprints as possibilities, contextualise older evidence ("best read as evidence about X") before noting limits, and prefer realised data over expired projections.
- **Develop lean, originator-attributed theory.** Develop a small set of core concepts deeply, folding satellite concepts into them unless the brief prescribes a full list. Attribute each concept to its originator (citing later readings as applications), and label a framework by name only when citing its theorist.
- **Use discipline context as an evidence layer.** When connecting to a specific discipline or practice setting, keep the main question central and apply theory only where the evidence holds.
- **Assign distinct roles to explanatory theory and action frameworks.** When a task asks both to explain a case and to propose interventions, use explanatory theories for the mechanism and an implementation or instructional framework to organise the response, unless the brief assigns one framework to both roles.
- **Organise by argument function and RQ categories.** Give each paragraph one distinct job (definition, pattern, contrast, mechanism, qualification, counterargument, implication, or decision) so sections advance distinct mechanisms. For RQ-driven reviews and reports (outside requested annotated bibliographies), organise sections by the RQ's analytic categories so subheadings read as an argument map and each paragraph's opener names which part of the RQ it serves.
- **Verify NotebookLM syntheses against originals.** Treat NotebookLM output as a retrieval aid and verify every central, numerical, quoted, ambiguous, or disputed claim in the underlying source.
- **Lead critical analysis with judgment and design impact.** Compare sources, state a judgment, and apply it to the design; consolidate recurring corpus limitations into a concise closing statement unless the rubric requires per-paragraph critique.

## Calibration-pack integrity

Treat `argument-map.md` as a claim artifact: re-verify every number, statistic, quotation fragment, and author/venue fact against originals before reusing it downstream, and update the map whenever a draft correction drops a figure or fixes metadata. To stress-test a high-stakes pack with independent whole-draft alternatives, follow `references/delegated-drafting.md`.

## Gate

Pass when the thesis answers the exact command verb, the anchor case stays explicit, every central claim rests on subfield-matched grounded evidence with originator-attributed concepts, causal/scope claims are calibrated, RQ/criterion paragraph budgets fit the word limit, and critical analysis engages real tension or counterevidence.
