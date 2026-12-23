# Worker artifact admission and recovery

Read before admitting any worker output into synthesis or adjudication.

## Shared admission

Verify that the producing task is terminal and the canonical artifact:
- is complete and on-task, including its ending;
- matches the declared input revision and task/session receipt;
- contains the evidence locators and outputs requested for its role;
- distinguishes missing evidence and uncertainty;
- records any provenance or exposure limitations.

Store transport receipts separately. You MUST NOT accept a plan as execution, a file's existence as completion, or a worker's self-reported identity as provenance, because each can misreport incomplete or unverified work.

## Role-specific checks

| Role | Additional checks |
|---|---|
| Source analyst / scout | Source coverage, verified excerpts/calculations; candidate IDs and freeze order only when candidate discovery is requested |
| Synthesiser | Admitted inputs covered; duplicates and source dependence handled; uncertainty retained |
| Reviewer | Findings match supplied criteria and evidence; selection fields only when requested |
| Generator | Requested artifact and constraints satisfied; see [generative-jury.md](generative-jury.md) |

Treat a scout's local preference as local input rather than global adjudication; a juror asked to choose an option may legitimately return a winner.

## Quote and registry verification

Apply these guards before trusting automated checks or upholding `fabricated` verdicts:

- **Scope and punctuation:** Scope verbatim checks to body prose (excluding reference titles and filenames) and normalize typographic curly quotes and apostrophes before matching or counting; validate check scripts against known positives.
- **Identity-tolerant registry lookup:** Verify accused citations against registry rows using surname-plus-punctuation or word-boundary patterns rather than fragile exact strings, and record the query pattern. Treat fabrication verdicts as reversible when contested.
- **Order, attribution, and ellipses:** Flag every ellipsis-spliced quote for manual semantic check, and verify fragment order, speaker attribution, and claimed direction alongside token presence so spliced or reversed fragments cannot invert meaning.
- **Pretraining convergence:** Check suspicious strings produced identically by independent generators against local originals and real publication titles before ruling fabrication.
- **No recalled continuations:** You MUST NOT complete a truncated quote from memory or surrounding context, because recalled continuations are fabrications even when the visible half is verbatim; re-open the full source.

## Disposition

| State | Meaning |
|---|---|
| Pass | Complete, in-scope, and supported for the declared role |
| Evidence usable; interpretation withheld | Source work checks out, while interpretation, ranking, or exposure breached protocol |
| Reject / repair | Incomplete, contaminated, unsupported, or provenance cannot be reconstructed |

Keep report validity separate from panel readiness and keep missing expected slots visible. You MUST NOT present a partial panel as the planned full panel, because omitted slots change the coverage claim.

## Partial-run recovery

Preserve failed attempts and allocate distinct output paths for retries. When an earlier stage completed before failure, snapshot its artifact, assign only the remaining work, verify the completed stage is unchanged, and record authorship by stage. You MUST NOT regenerate candidates after exposure to rankings, because ranking exposure invalidates blind discovery.

If discovery failed before freeze, restart it in a fresh blind session. If exposure was contaminated, reuse only independently verified source findings and discard the compromised interpretation. Record worker/task, input revision, artifact, deviations, admission state, and unresolved checks in a concise ledger.
