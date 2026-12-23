---
name: evidence-review
description: "Audit existing evidence-backed claims, verify citation chains, adjudicate independent reviewer findings, or run exposure-controlled staged analysis."
license: MIT
metadata:
  version: "2.7.0"
  author: Hestia, Hermes Agent
  platforms: [macos, linux, windows]
  hermes:
    tags: [research, evidence, citations, synthesis, review, adjudication]
    related_skills: [arxiv]
---

# Evidence Review

Route by what work remains to be done. Default to an existing-artifact audit when supplied material is sufficient; if gaps emerge, add only the targeted evidence needed.

## Requirements language

In this skill and its references, `MUST`, `MUST NOT`, `SHOULD`, `SHOULD NOT`, and `MAY` carry BCP 14 meanings ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) only when capitalized. Ordinary workflow steps and guidance use plain English.

## Workflow router

| Remaining work | Read |
|---|---|
| Audit an existing artifact, evidence pack, or citation chain | [`references/single-panel-review.md`](references/single-panel-review.md) |
| Blind candidate selection or exposure-controlled staged synthesis (parallel source gathering → `open-swarm`) | [`references/staged-synthesis.md`](references/staged-synthesis.md) |
| Collect multiple independent judgments on the same material (works with either workflow) | [`references/review-jury.md`](references/review-jury.md) |

## Evidence and adjudication rules

- **Primary verification:** Verify load-bearing claims against originals, preserving source identity and exact page, section, data, or excerpt locators.
- **Hash deduplication before counting:** Deduplicate corpus files by hash before computing participant counts, per-unit tallies, or Methods `N` (distributed datasets often ship byte-identical files under different speaker names).
- **Finding taxonomy:** Keep `unsupported`, `contradicted`, and `not verifiable` distinct; align claim strength with directness and transfer limits.
- **Exposure hygiene:** Record each independent stage's exact input revision and allowed exposure.
- **Evidence over vote count:** Resolve disagreements by type:

| Disagreement | Resolution method |
|---|---|
| Fact | Re-read or recompute from the primary source (including identity and directness) |
| Value weight | Apply user priorities and expose trade-offs |
| Method preference | Test method fit and limitations |
| Wording / scope | Check whether narrowing the claim resolves the objection |

- **Output scope:** Return findings or synthesis as requested; rank options or select a backup only when asked. Audits report proposed corrections and apply them only when revision is in scope.
- **Reviewer independence:** Prefer reviewers with zero prior exposure to draft creation or prior verdicts; cross-family diversity adds signal when available. Log reviewer lineage and actual prior exposure in the adjudication ledger. Judge findings strictly against frozen evidence; you MUST NOT assume vendor-level leniency or reweight scores without a declared protocol or observed calibration, because ungrounded adjustments fabricate calibration.

## Dispatch

Dispatch reviewer seats via the host's built-in subagent/thread tool; route seats requiring another model family through `t3`. Read [`references/dispatch.md`](references/dispatch.md) for isolated task directories, model/effort selection, recovery, and seat independence.

## Conditional references

| Open when | Read |
|---|---|
| Admitting worker outputs or recovering an incomplete stage | [`references/artifact-audit.md`](references/artifact-audit.md) |
| Independently generating alternatives for comparison | [`references/generative-jury.md`](references/generative-jury.md) |
| Deliverable makes a consequential action, route, or eligibility recommendation | [`references/decision-support-audit.md`](references/decision-support-audit.md) |
| Verifying fixes or running a fresh post-revision review | [`references/round2-pack-checklist.md`](references/round2-pack-checklist.md) |
| Choosing academic research questions across datasets | `academic-writing` → `references/question-multi-dataset.md` |
| Diagnosing why an artifact stalls one grade band below target | `academic-writing` → `references/band-gap.md` |
| Integrating literature workers, directness, or overlapping reviews | [`references/literature-evidence-integration.md`](references/literature-evidence-integration.md) |
| Designing coverage partitions or testing MECE fit | [`references/research-principles.md`](references/research-principles.md) |

## Done when

Every load-bearing claim is verified against primary sources with exact locators, findings separate `unsupported`/`contradicted`/`not verifiable`, reviewer lineage and exposure are logged, and any revision stays strictly within requested scope.
