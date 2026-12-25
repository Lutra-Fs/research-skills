# Iteration findings

Historical note: F-001, F-003 and F-005 record pre-v0.9 design history (the schema-v3 manifest era); the current contract is `SKILL.md` plus `scripts/check.py`.

## F-001: Preserve options selectively

- Pattern: a successful high-stakes run equated optionality with keeping two routes active.
- Root cause: the audit measured reversibility and option value but not present executability, carry cost, deadline interference, or reactivation cost.
- Delta: classify options as `active`, `hedge`, `monitor`, `deferred`, or `rejected`; require a current exercise path and justified carry cost for active work.
- Preserve: continue separating immediate and long-term objectives and retain explicit re-evaluation triggers.
- Risk: status labels can become decorative unless the final actions match them.

## F-002: Child conversations are not a reliable protocol

- Pattern: artifacts were reliable, but one wait was interrupted and a reviewer recheck depended on a follow-up turn.
- Root cause: the workflow treated child chat continuity as more reliable than the host and filesystem contract.
- Delta: make every child brief self-contained; accept only terminal status plus a valid artifact; use a fresh child for repair or recheck.
- Preserve: leader-only integration, isolated writes, no worker mesh, and truthful handle reporting.
- Risk: hosts without terminal-status APIs can provide only auditable, not cryptographic, completion evidence.

## F-003: Structural validation needs stronger receipts

- Pattern: declared query counts, nonempty handles, and bulk source-key presence could pass without strong reconciliation.
- Root cause: schema v2 checked existence more than cross-artifact consistency.
- Delta: schema v3 reconciles worker receipts and query totals, rejects duplicate/unverified handles on complete runs, preserves exact input/draft artifacts, and requires a fresh recheck after `FIX`.
- Preserve: validator remains structural and does not claim semantic truth.

## F-004: Explicit deliverable beats inferred topology

- Pattern: an option-lifecycle correction was first promoted into a global invariant and then overcorrected with a new `task_mode` schema, even though the benchmark prompt already specified the number and shape of alternatives.
- Root cause: the skill abstracted away a clear user instruction instead of preserving the requested deliverable shape.
- Delta: remove `task_mode`; record explicit outputs and counts in the plan, analyze the routes the user requested, and never manufacture additional routes from research depth alone.
- Preserve: use carry-cost and option-status checks when they materially test a requested consequential recommendation.
- Risk: a generic template can still suppress or expand explicit deliverables unless the plan audits them verbatim before partitioning.

## F-005: Protocol is not transport

- Pattern: completion, artifacts, cancellation, capacity, and audit identity were described using one harness's task/handle/filesystem vocabulary.
- Root cause: portable semantic obligations and runtime transport mechanisms were conflated.
- Delta: define executor, execution receipt, artifact locator, completion evidence, and adapter; require capability mapping before fan-out while keeping legacy schema fields backward-compatible.
- Preserve: one-shot isolated outputs, leader-only integration, deterministic validation, and truthful partial results.
- Risk: the reference filesystem adapter can still be mistaken for the universal implementation unless every non-file adapter materializes an equivalent validation bundle.
