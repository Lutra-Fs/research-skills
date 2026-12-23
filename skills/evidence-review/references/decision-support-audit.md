# Decision-support audit

Read this only when the requested deliverable makes a consequential recommendation or candidate-specific eligibility/action judgment (from `open-swarm`, staged synthesis, or an existing-report audit). Write the result to `decision-audit.md` in the run or task directory. Evidence syntheses, literature reviews, factual maps, causal analyses, and descriptive comparisons skip this audit unless the user also asks what action to take.

The audit converts source-backed facts into candidate-applicable decisions; a single candidate action, go/no-go choice, or dominant route is valid.

## 1. Preserve the user decision policy

Create `## User decision policy` in `decision-audit.md`. Classify each load-bearing input before treating it as evidence:

| Type | Meaning | Treatment |
|---|---|---|
| `user_constraint` | A boundary the user has chosen | Respect it unless impossible, unsafe, unlawful, or the user explicitly asks to challenge it |
| `user_preference` | A value or trade-off weight | Use it in ranking; you MUST NOT present it as an external fact, because user weights are policy rather than evidence |
| `supplied_fact` | A factual statement supplied by the user | Use as a planning input; label unverified when documents or current status control |
| `external_claim` | A claim about policy, eligibility, markets, or third parties | Verify from the appropriate source before making it load-bearing |
| `open_assumption` | A proposition neither fixed by the user nor established by evidence | Keep conditional and attach a verification action |

Record the task-specific inputs in a nonempty table using this exact header:

| Input | Type | Evidence status | Decision treatment |
|---|---|---|---|
| ... | one allowed type above | provided / verified / unverified / not_applicable | ... |

Separate objective layers and time horizons: a route can stay inactive for the immediate objective while remaining valid long-term. If a user-set constraint conflicts with the stated objective, surface the trade-off and ask only when the conflict materially changes the plan; you MUST NOT silently override a user constraint, because policy boundaries belong to the user.

## 2. Price option value instead of maximizing it

Create `## Option status and carry cost`. Classify the actual candidate action and any meaningful alternatives supported by the task:

| Status | Use when | Present action |
|---|---|---|
| `active` | Principal executable route inside the decision horizon | Commit the required work and checkpoints |
| `hedge` | Independently reduces a major downside, is executable, and has acceptable carry cost | Maintain only the minimum evidence or action needed |
| `monitor` | No material action is justified yet, while a named signal could change ranking | Observe the named signal at a bounded cadence |
| `deferred` | May matter later, cannot or should not be exercised before a milestone/date | Take no active execution step; state the reactivation trigger |
| `rejected` | Inapplicable, dominated, incompatible with user policy, or unjustifiably costly | Remove from the recommendation and state why |

Record the result in a nonempty table using this exact header:

| Option | Objective / horizon | Status | Executable now / prerequisites | Carry cost | Benefit before next gate | Reactivation cost | Current action | Trigger |
|---|---|---|---|---|---|---|---|---|
| ... | ... | active / hedge / monitor / deferred / rejected | ... | ... | ... | ... | ... | ... |

Include concrete carry costs (time, money, attention, identity dilution, deadline interference), reactivation cost after deferral, and exact reactivation or rejection-reversal triggers.

You MUST NOT invent a second route merely to populate the table or recommend an active dual track merely because two routes remain imaginable, because spurious options distort execution budget and carry cost. Keep `active` and `hedge` options to routes with a credible near-horizon exercise path and downside protection that justifies carry cost; deferred options consume no current execution budget.

## 3. Audit state transitions

Create `## State-transition audit` for every pathway whose stages change eligibility, rights, status, access, or risk:

| Pathway | Current state | Required trigger or filing | Next state / effect | Controller | Evidence | Unknowns |
|---|---|---|---|---|---|---|

Include at least one data row whenever a staged pathway affects the recommendation; otherwise write `Not applicable: <reason>` under the heading instead of an empty table.

Distinguish at least:

- a program or role existing versus the candidate being eligible;
- eligibility versus invitation, selection, authorization, or admission;
- an expression of interest versus a filed application;
- a qualification or assessment versus registration, employment permission, or an offer;
- a pending application versus the rights or protections it actually creates;
- an external outcome versus the user's controllable preparation action.

You MUST NOT compress several state changes into one arrow, because collapsing gates hides external blockers and ungranted rights. Name the exact trigger, controller, effect, and unknowns.

## 4. Audit load-bearing propositions

A proposition is load-bearing when changing it could change the recommended route, status, deadline, cost, or fallback. Create `## Load-bearing propositions` with one row per proposition:

| Recommendation or claim | External rule/evidence | Candidate fact required | Eligibility predicate / disqualifier | Applies? | Controllability | Deadline / sequence | Decision impact if wrong | Status |
|---|---|---|---|---|---|---|---|---|

Include at least one task-specific data row; a header-only table fails the pass condition.

Allowed applicability values: `yes`, `no`, `unknown`, `not_applicable`.

Allowed controllability values:

- `direct` — the user can complete the action;
- `influenceable` — effort changes odds without deciding the outcome;
- `external` — invitation, approval, employer choice, market, or policy decision;
- `unknown`.

You MUST NOT write an external event as though it were a user action, because the user cannot execute an external approval or invitation. Replace promised outcomes with a controllable preparation action plus a fallback trigger.

## 5. Apply source precedence and applicability

Default source precedence:

1. current official rule, regulator, or first-party program document;
2. primary data or authoritative professional guidance;
3. reputable secondary explanation;
4. community experience as a lead only.

You MUST NOT let a rumor or community anecdote override a current official source without direct evidence that the official source is stale, inapplicable, or contradicted by another authoritative source, because unverified anecdotes corrupt eligibility judgments. For every benefit, route, permission, subsidy, or credential, verify both the benefit and its entry conditions.

## 6. Recompute numbers and timelines

Independently recompute every load-bearing calculation from named inputs and show the arithmetic or timeline in `decision-audit.md`.

Check:

- every point, credit, tax, fee, experience, and maintenance component is included;
- age or date bands use an exact date when required, otherwise remain conditional;
- prerequisites finish before downstream deadlines;
- waiting for an invitation or approval is counted as external, never guaranteed;
- scenarios respect minimum statutory or program durations;
- option carry costs cite concrete support rather than claiming "near zero".

If two workers or sources calculate different results, resolve from inputs before drafting; you MUST NOT average them, because averaging conflicting formulas produces a fabricated number.

## 7. Run adversarial recommendation review

Ask an independent reviewer to attack the proposed recommendation using frozen evidence:

- Which premise, if false, reverses the ranking or option status?
- Which user constraint or candidate-specific disqualifier was ignored?
- Which apparently low-cost option has hidden maintenance, service, or opportunity cost?
- Is a deferred route kept active only to make the plan look balanced?
- Does the plan rely on an external event arriving by a chosen date?
- Does the downside plan remain lawful, safe, and executable?
- Did the evidence establish a pathway, or only show that an occupation, program, or product exists?

Whenever the reviewer breaks a load-bearing premise, update the recommendation, option statuses, scenario tree, and audit rows; Red Team text that leaves a contradicted main recommendation untouched fails this gate.

## 8. Pass condition

Start `decision-audit.md` with `Decision: PASS` only when:

- user decision policy is separated from external evidence;
- user-policy, option-status, and load-bearing-proposition tables contain task-specific rows;
- every `active` or `hedge` option has a near-horizon exercise path and justified carry cost;
- every `deferred` option has no disguised active work and names a reactivation trigger;
- every `rejected` option is removed from current recommendations;
- all load-bearing state transitions name the exact trigger, controller, effect, and unknowns;
- every proposition is verified or explicitly conditional;
- all `no` applicability results are removed from the recommendation;
- each `unknown` has a named verification action or fallback;
- arithmetic and timelines reconcile;
- external outcomes have trigger dates and executable fallbacks;
- the final recommendation changed wherever adversarial review required it.

Otherwise start the file with `Decision: REPAIR` and do not draft the final recommendation.
