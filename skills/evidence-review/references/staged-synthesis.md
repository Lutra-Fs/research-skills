# Staged independent evidence synthesis

Use when independent analysis is needed before synthesis or selection (judgment, selection, or blind discovery). Existing-artifact reviews use [single-panel-review.md](single-panel-review.md), even with multiple reviewers.

## Parallel source work belongs to open-swarm

Fan-out research (partitioning, worker task cards, receipts, evidence freeze) belongs to `open-swarm`. When a question requires several independent workers gathering sources, suggest `/open-swarm` for the user to launch and return here for admission, directness, synthesis, and any jury; gather directly only when one or two readers suffice.

## Exposure control and coverage partitioning

Set the question, evidence units, allowed exposure, material gaps, and deliverable up front. Each task brief states inputs, allowed tools, scope, locators, and output contract. Keep prior preferences and other workers' interpretations out of independent stages, freezing inputs and outputs at boundaries that require independence.

Choose the coverage structure from the question rather than a preset template:
- Use mutually exclusive, collectively sufficient (MECE) partitions when the question has a clean boundary and checking coverage gaps benefits from it.
- Use overlapping perspectives when constructs (such as policy, context, and implementation) interact, or when probing supporting evidence, counterevidence, and boundary conditions.
- For exploratory qualitative work or small corpora, allow themes to emerge first and audit gaps afterwards; add a separate adversarial worker only when counterevidence can change the inference.

Distinguish retrieved, admitted, and used evidence whenever counts matter, and hash-deduplicate corpora before counting ([../SKILL.md](../SKILL.md)).

## Candidate-selection tasks

`open-swarm` does not cover blind discovery, so apply this sequence here:

1. Generate candidates and test answerability without prior favourites.
2. Freeze candidate IDs, wording, and supporting evidence.
3. Inspect novelty, competitor, or overlap context only after freeze if blind discovery is needed (supply feasibility constraints up front).
4. Return local assessments without declaring a global winner.

For academic selection, use `academic-writing` → `references/question-multi-dataset.md`. For independent artifact generation, use [generative-jury.md](generative-jury.md). Admit worker outputs via [artifact-audit.md](artifact-audit.md).

## Synthesis and adjudication

Create separate method or domain lanes only where different evidence traditions need distinct validity checks. Give competing lanes symmetric consideration rather than framing one lane as a challenge to an already chosen winner. Organize synthesis around themes, mechanisms, or tensions where appropriate (source inventories and citation audits may stay item-by-item). For literature synthesis, use [literature-evidence-integration.md](literature-evidence-integration.md).

When independent comparative judgment is needed, prepare a neutral pack with comparable evidence depth and use [review-jury.md](review-jury.md). Resolve disputes via [../SKILL.md](../SKILL.md). Return the requested synthesis, supported findings, and remaining uncertainty; for selection, include the recommendation, strongest alternative, trade-offs, and evidence that could change the decision (add a backup only when requested).

## Stop

Finish when requested evidence units are covered, material claims are verified, required review outputs are admitted, and the requested synthesis is delivered. Record unresolved gaps rather than fabricating closure. Stop adding workers when coverage repeats, budget is reached, or missing inputs require user or external action.
