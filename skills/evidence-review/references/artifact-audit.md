# Worker artifact admission and recovery

Read before using a worker output in synthesis or adjudication.

## Shared admission

Check that the producing task is terminal and the canonical artifact:
- is complete and on-task, including its ending;
- matches the declared input revision and task/session receipt;
- contains the evidence locators and outputs requested for that role;
- distinguishes missing evidence and uncertainty;
- records any provenance or exposure limitations.

Preserve transport receipts separately. You MUST NOT accept a plan as execution, a file's existence as completion, or a worker's identity claim as provenance, because each can misreport incomplete or unverified work. A complete final result can be saved as the canonical artifact with its receipt.

## Role-specific checks

| Role | Additional checks |
|---|---|
| Source analyst/scout | Source coverage, verified excerpts/calculations; candidate IDs and freeze order only when candidate discovery is requested |
| Synthesiser | Admitted inputs covered; duplicates and source dependence handled; uncertainty retained |
| Reviewer | Findings match supplied criteria and evidence; selection fields only when requested |
| Generator | Requested artifact and constraints satisfied; use [generative-jury.md](generative-jury.md) |

Treat a scout's local preference as local input rather than global adjudication; a juror asked to choose an option may legitimately return a winner.

## Quote verification

Programmatic verbatim checks need these guards:

- Scope checks to body text and inspect regex extraction patterns before trusting `fabricated` verdicts: simple `"..."` matching produces false positives on reference-list titles, filenames, and quoted-word meta-discussion.
- Normalize typographic apostrophes and quotes before comparing verbatim quotes or counting linguistic patterns (negations, hedges, discourses): generators emit straight quotes while sources often hold curly ones, so straight-quote regexes silently undercount curly-quote corpora. Validate audit scripts against known visible positives before trusting counts.
- Flag every quoted fragment containing an ellipsis for manual semantic review: verbatim halves can still splice hedged uncertainty into an assertion.
- Check suspicious strings produced identically by independent generators against the full local corpus and known publication titles before ruling fabrication, because generators share real titles and prose from pretraining.
- Verify fragment order, speaker attribution, and claimed direction alongside token membership: reversed verbatim fragments manufacture conditionals, protocol prompts quoted under an interviewee misattribute the interviewer's words, and a short verbatim quote can invert a relation ("corroborating the survey" vs "corroborating each other").
- You MUST NOT complete a truncated quote from memory or surrounding context, because recalled continuations are fabrications even when the visible half is verbatim; re-open the full source.
- Assert that every hand-written adjudication override fires by comparing fired count against list length: substring overrides silently miss on case, curly apostrophes, renamed entity labels, or shadowed keys while the output table still renders complete.

## Disposition

| State | Meaning |
|---|---|
| Pass | Complete, in-scope and supported for the declared role |
| Evidence usable; interpretation withheld | Source work checks out, while interpretation, ranking, or exposure breached the protocol |
| Reject / repair | Incomplete, contaminated, unsupported, or provenance cannot be reconstructed |

Keep report validity separate from panel readiness. Keep missing expected slots visible; you MUST NOT present a partial panel as the planned full panel, because omitted slots change the coverage claim.

## Partial-run recovery

Preserve failed attempts and allocate distinct output paths for retries. If a stage completed before failure, snapshot its artifact, assign only the remaining work, verify the completed stage is unchanged, and record authorship by stage. This applies to frozen discovery followed by unfinished context screening; you MUST NOT regenerate candidates after exposure to rankings, because ranking exposure invalidates blind discovery.

If discovery failed before freeze, restart it in a fresh blind session. If exposure was contaminated, reuse only independently verified source findings and discard the compromised interpretation.

Record worker/task, input revision, artifact, deviations, admission state, and unresolved checks in a concise ledger.
