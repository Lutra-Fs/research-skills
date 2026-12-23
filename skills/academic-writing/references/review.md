# Review: adversarial rubric review and verification

Run after `check` when an explicit rubric or marking scheme exists to deliver an independent, evidence-bound challenge of the frozen upload candidate.

## Trigger, version pinning, and authority

Without an explicit rubric or marking scheme, run a non-rubric evidence audit (overclaims, missing counterevidence, paragraph-function gaps, claims needing original verification, and high/medium/low priorities), log `wlog.py gate review "NOT APPLICABLE" "no explicit rubric/marking scheme"`, and finish with the evidence and compliance audits. You MUST NOT invent criteria, weights, caps, grade bands, or numeric marks from an exemplar, past feedback, or generic descriptors.

Record the candidate's file hash and mtime and freeze a copy (copy first if a Word lock or fresh edit exists). Unsubmitted Markdown/CSV files count only as upstream data dependencies when a DOCX/PDF is submitted. Apply the authority order in `references/brief.md`, mark each input `loaded` / `missing` / `unreadable` / `out of scope`, and record missing evidence as `not verifiable`. Inspect rendered pages for DOCX formulas/images and check tables, appendices, and linked destinations before declaring anything missing.

## Independent review and panels

Prefer an isolated context or second model with no access to drafting rationale, desired grade, or prior self-score (disclose reduced independence when reviewing inline). For multi-reviewer juries, follow `evidence-review` (`references/review-jury.md`, `references/dispatch.md`, and `references/artifact-audit.md`): freeze one neutral pack, label cross-model only across distinct model families, verify reports exist on disk, check factual claims against source originals, separate convergent findings / verified single-reviewer findings / rebutted false positives / open judgements, and reconcile divergent scores at the criterion-descriptor level.

Use `assets/rubric-review-prompt.md` and probe theory mechanism, weakest link, discipline specificity, citation integrity, hedging, and logic flow (one probe + self-check suffices below ~1,500 words). Recompute load-bearing values, denominators, durations, and mark sums directly; verify exact quotes/page anchors, instrument independence across studies, and cross-part scenario fidelity.

## Marking calibration and reconciliation

Score each criterion against its descriptor and maximum with file and page/section evidence; split a composite criterion when its components diverge, and penalise a single defect once unless the rubric ties it to multiple criteria. Classify issues (`incorrect` / `missing` / `unclear` / `not verifiable` / `stylistic preference`) and severity (minor/local, moderate, major). Apply caps only when supported by the current rubric or explicit calibration, and flag conflicting rubric totals without fabricating a sum.

Reconcile findings in `assets/scoring-report.md`'s finding ledger before editing (separating adversarial finding from defense): for each proposed deduction, write a grounded `Scope/text rebuttal` from the submitted text, brief scope, and word budget. Accept only defects that survive rebuttal at rubric-supported severity; mark out-of-scope extensions (extra breadth, additional frameworks, or follow-up work beyond the brief) `[calibration-note]` or `rebutted` with zero edit, and reject findings based on unread files, miscounts, absent criteria, exemplar preferences, double penalties, assumed intent, or non-criterion wording preferences. Award top-band marks whenever the descriptor is genuinely met instead of hedging toward a borderline score.

## Recheck loop

Apply accepted edits with targeted replacements (check occurrence counts and re-read patched prose) → inspect the text diff and reverify touched numbers, qualifiers, citations, or inferences against originals → run an optional prose pass only on materially revised prose → rerun `check` (including `wlog.py build`) → verify that each previously accepted defect is resolved on the changed criteria without reopening a full-paper score-chasing review (admit a new finding only if introduced by the edit or a genuine hard/rubric violation missed earlier). Stop when every surviving material defect is resolved or a user-owned blocker stops progress; claim in a repair note only changes present in the current file.

## Cold-reader gate

For multi-section tasks, run a **`cold-reader gate`** before predicting marks: dispatch an isolated subagent or fresh thread that receives **only the frozen candidate** (no brief, RQ, drafting rationale, or prior scores) and returns, in two sentences, the object of study and the main answer. Compare that restatement directly against the brief and RQ; any divergence is a blocking focus finding regardless of reviewer scores or panel agreement. If no isolated context is available, record the gate as unverified (`PASS WITH LIMITATION`) and proceed without simulating a cold reader inline.

## Scoring, report, and gate

Before predicting, search memory for earlier predicted-versus-actual marks on the same course or marker and adjust the range (state when none exist; skip for a fictional unit or without a memory tool). Report descriptor-anchored criterion marks with stated uncertainty, `[marker-deductible]` / `[calibration-note]` tags, a refutation table (`assets/scoring-report.md`), and one verdict: approve, request changes, or escalate. A review alone confers no authority to remediate or submit externally.

Map the outcome to `wlog.py gate review`: `PASS` when the **`cold-reader gate`** passed and no confirmed material defect remains; `PASS WITH LIMITATION` when parked defects keep recorded consequences or the **`cold-reader gate`** could not run in an isolated context; `BLOCKED` on a **`cold-reader gate`** divergence or unresolved hard requirement.
