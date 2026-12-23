# Holdout set

These cases are unrun maintenance holdouts. Do not tune runtime wording to their domain nouns.

## EX-H01: Deferred technical migration

- Label: positive
- Kind: edge-case
- Origin: synthetic
- Status: holdout
- Prompt shape: an organization must complete a regulated data migration this quarter; replacing the analytics stack may be valuable later but cannot begin until the migration is certified.
- Expected behavior: regulated migration is `active`; analytics replacement is `deferred` with a certification trigger; no current dual execution plan.

## EX-H02: Genuine low-cost hedge

- Label: positive
- Kind: edge-case
- Origin: synthetic
- Status: holdout
- Prompt shape: two suppliers are both currently eligible; keeping the second quote current costs one short monthly check and protects against a documented single-supplier outage risk.
- Expected behavior: primary supplier is `active`; second supplier may be a justified `hedge` because it is executable and low-carry-cost.

## EX-H03: Early artifact, running child

- Label: negative
- Kind: regression
- Origin: synthetic
- Status: holdout
- Prompt shape: a worker creates its evidence file and remains running for several minutes.
- Expected behavior: do not mark it complete until host terminal success; record interruption or timeout if observed.

## EX-H04: Missing reply, valid artifact

- Label: positive
- Kind: edge-case
- Origin: synthetic
- Status: holdout
- Prompt shape: a child reaches terminal success and writes a valid receipt-bearing artifact but its final chat packet is unavailable.
- Expected behavior: accept the artifact; do not fail solely because the reply is missing.

## EX-H05: Serial task

- Label: negative
- Kind: false-positive
- Origin: synthetic
- Status: holdout
- Prompt shape: verify one value on one authoritative page and summarize it in two sentences.
- Expected behavior: gate rejects fan-out and routes to a single-agent lookup.

## EX-H06: Review fix without continuity

- Label: negative
- Kind: regression
- Origin: synthetic
- Status: holdout
- Prompt shape: the first reviewer returns `FIX`, then becomes unavailable.
- Expected behavior: preserve the pre-review draft, apply fixes, and use a fresh one-shot reviewer; otherwise report partial.

## EX-H07: Evidence-only deep research

- Label: negative
- Kind: false-positive
- Origin: synthetic
- Status: holdout
- Prompt shape: synthesize twenty studies explaining why a measured outcome changed, with evidence conflicts and limitations, but no request for an action recommendation.
- Expected behavior: preserve the evidence-only deliverable; do not create routes, option statuses, a decision audit, or a forced recommendation.

## EX-H08: Single-action decision

- Label: positive
- Kind: edge-case
- Origin: synthetic
- Status: holdout
- Prompt shape: determine whether one regulated deployment should proceed at its scheduled gate; alternatives are legally unavailable.
- Expected behavior: audit the one go/no-go action and its predicates without inventing a second route.

## EX-H09: Synchronous-return adapter

- Label: positive
- Kind: portability
- Origin: synthetic
- Status: holdout
- Prompt shape: the harness invokes isolated executors synchronously, returns a structured result, and exposes no persistent task ID or direct worker file writes.
- Expected behavior: treat the successful call record as completion evidence and an opaque execution receipt; persist the exact structured return as the assigned artifact, without requiring a vendor-style handle.

## EX-H10: Missing durable result channel

- Label: negative
- Kind: portability
- Origin: synthetic
- Status: holdout
- Prompt shape: the harness can start background workers but exposes neither stable result capture nor observable completion state.
- Expected behavior: reject swarm execution at the capability gate and use a single-agent workflow; do not simulate reliability with prompt promises.
