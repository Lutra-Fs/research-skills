# Decision-support audit

Read only when the deliverable makes a consequential recommendation or candidate-specific eligibility/action judgment (from `open-swarm`, staged synthesis, or an existing-report audit). Write the output to `decision-audit.md` in the run or task directory. Skip for evidence syntheses, literature reviews, factual maps, causal analyses, and descriptive comparisons unless the user also asks what action to take.

A single candidate action, go/no-go call, or dominant route is valid.

## 1. User decision policy

Create `## User decision policy` with a nonempty table classifying every load-bearing input before treating it as evidence:

| Input | Type | Evidence status | Decision treatment |
|---|---|---|---|
| ... | `user_constraint` / `user_preference` / `supplied_fact` / `external_claim` / `open_assumption` | `provided` / `verified` / `unverified` / `not_applicable` | ... |

- `user_constraint`: user-chosen boundary — respect unless impossible, unsafe, unlawful, or explicitly challenged; you MUST NOT silently override a user constraint, because policy boundaries belong to the user.
- `user_preference`: value or trade-off weight — use in ranking; you MUST NOT present it as an external fact, because weights are policy rather than evidence.
- `supplied_fact`: user-supplied fact — use as planning input; mark `unverified` when official documents or current status control.
- `external_claim`: claim about policy, eligibility, markets, or third parties — verify before making load-bearing.
- `open_assumption`: neither user-fixed nor verified — keep conditional with a named verification action.

Separate objective layers and time horizons (a route may stay inactive now yet remain valid later). Surface constraint-vs-objective conflicts and ask only when they materially change the plan.

## 2. Option status and carry cost

Create `## Option status and carry cost` with a nonempty table classifying the candidate action and any genuinely supported alternatives:

| Option | Objective / horizon | Status | Executable now / prerequisites | Carry cost | Benefit before next gate | Reactivation cost | Current action | Trigger |
|---|---|---|---|---|---|---|---|---|

Allowed statuses:
- `active` — principal executable route inside the decision horizon (commit work and checkpoints).
- `hedge` — independently reduces a major downside, executable now, justified carry cost (maintain minimum needed).
- `monitor` — no active work yet, named signal could change ranking (observe at bounded cadence).
- `deferred` — may matter later, not exercised before a milestone/date (no active execution budget; state reactivation trigger).
- `rejected` — inapplicable, dominated, policy-incompatible, or unjustifiably costly (remove from recommendation and state why).

Specify concrete carry costs (time, money, attention, identity dilution, deadline interference), reactivation costs, and exact reversal/reactivation triggers. You MUST NOT invent a second route to populate the table or recommend an active dual track for symmetry alone, because spurious options distort execution budget and carry cost.

## 3. State-transition audit

Create `## State-transition audit` for every staged pathway that changes eligibility, rights, status, access, or risk (or write `Not applicable: <reason>` if none applies):

| Pathway | Current state | Required trigger or filing | Next state / effect | Controller | Evidence | Unknowns |
|---|---|---|---|---|---|---|

Distinguish existence of a program/role from candidate eligibility; eligibility from invitation, selection, authorization, or admission; expression of interest from a filed application; qualification from registration, work rights, or an offer; pending application from granted protections; and external outcomes from user-controllable preparation. You MUST NOT compress multiple state changes into one arrow, because collapsing gates hides external blockers and ungranted rights.

## 4. Load-bearing propositions

A proposition is load-bearing when changing it could change the recommended route, status, deadline, cost, or fallback. Create `## Load-bearing propositions` with at least one task-specific row:

| Recommendation or claim | External rule/evidence | Candidate fact required | Eligibility predicate / disqualifier | Applies? | Controllability | Deadline / sequence | Decision impact if wrong | Status |
|---|---|---|---|---|---|---|---|---|

- `Applies?`: `yes` / `no` / `unknown` / `not_applicable`.
- `Controllability`: `direct` (user completes it), `influenceable` (effort shifts odds), `external` (third-party approval, invitation, employer, market, or policy), or `unknown`.

You MUST NOT write an external event as a user action, because the user cannot execute an external approval or invitation; replace promised outcomes with a controllable preparation step plus a fallback trigger.

## 5. Source precedence and recomputation

Apply default source precedence: (1) current official rule, regulator, or first-party program document; (2) primary data or authoritative professional guidance; (3) reputable secondary explanation; (4) community experience as a lead only. You MUST NOT let community anecdotes override a current official source without direct evidence that the official source is stale, inapplicable, or contradicted, because unverified anecdotes corrupt eligibility judgments. Verify both every benefit and its entry conditions.

Independently recompute every load-bearing calculation and timeline from named inputs inside `decision-audit.md` (all points, credits, taxes, fees, experience, maintenance, exact date/age bands, prerequisite ordering, statutory minimum durations, and concrete carry costs; treat waiting for external approval as external). Resolve conflicting formulas from inputs rather than averaging them; you MUST NOT average conflicting calculations, because averaging produces a fabricated number.

## 6. Adversarial recommendation review

Have an independent reviewer attack the proposed recommendation on frozen evidence:
- Which false premise reverses the ranking or option status?
- Which user constraint or candidate disqualifier was ignored?
- Which "low-cost" option hides maintenance, service, or opportunity cost, or stays active merely to look balanced?
- Does the plan depend on an external event arriving by a chosen date, or confuse program existence with an executable pathway?
- Is every downside fallback lawful, safe, and executable?

Update the recommendation, option statuses, scenario tree, and audit rows wherever the attack breaks a load-bearing premise; Red Team text that leaves a contradicted recommendation unchanged fails this gate.

## 7. Pass condition

Start `decision-audit.md` with `Decision: PASS` only when:
- user policy is separated from external evidence, and tables in sections 1, 2, and 4 have task-specific rows;
- every `active`/`hedge` option has a near-horizon exercise path and justified carry cost, every `deferred` option has zero disguised active work plus a reactivation trigger, and every `rejected` option is removed;
- every load-bearing state transition names trigger, controller, effect, and unknowns;
- every proposition is verified or explicitly conditional, all `Applies? = no` items are removed, and every `unknown` has a verification action or fallback;
- arithmetic and timelines reconcile, external outcomes carry trigger dates and executable fallbacks, and the final recommendation reflects all sustained adversarial findings.

Otherwise start the file with `Decision: REPAIR` and hold drafting until repaired.
