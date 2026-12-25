# open-swarm specification (maintenance only)

## Intent

A bounded, auditable, harness-agnostic protocol for parallel research. Independent executors gather evidence on separable questions; the coordinator freezes it, drafts the deliverable, and an independent reviewer checks it. A small script verifies that each stage left its required artifacts. The skill is domain-neutral (policy, market, technical, academic).

## Scope

In: fan-out gate; one-shot executors with receipts; task cards and the worker evidence schema; replay/refresh/fresh evidence modes with a global search budget; one refill wave; frozen evidence pack; `research_summary`, `single_writer` and `multi_writer` report modes; independent review with fresh recheck; file-based stage machine and `scripts/check.py`.

Out: worker-to-worker messaging, recursive delegation, distributed-runtime machinery (locks, leases, consensus), platform-scale orchestration, document rendering, and proof that a source is true. Independent audit of an existing pack, juries, and the decision-support audit live in the `evidence-review` skill.

## Contract

- States: `planned → collected → frozen → drafted → reviewed → done`. `state.json` holds the claimed stage; `check.py` verifies each stage from files; only `check.py --promote` writes `done`.
- Exit artifacts per stage are listed in `SKILL.md`. `check.py` checks existence and shape (gate/review `Decision:` lines, worker receipt footers, query-budget arithmetic, evidence-pack sections, citation keys resolving to evidence definitions, no footnote-style markers, writer count for multi-writer, decision audit for high-stakes runs, distinct receipts). It does not judge truth.
- Confidence belongs to claims and sources, never to worker agreement.

## Routing

- `SKILL.md` — workflow, state machine, invariants, fan-out gate.
- `references/harness-contract.md` — capability gate and runtime mapping (subagents, agent teams, workflow engines).
- `references/evidence-budget.md` — evidence modes and search budget.
- `references/research-stage.md` — task cards, worker contract, evidence schema, collection, refill, freeze.
- `references/report-stage.md` — report modes, review and recheck.
- `references/multi-writer.md` — dependency-ordered chapter writing, merge, citation renumbering.

## Evaluation status

- Replay of the 2026-08-18 high-stakes decision benchmark run (single_writer, v0.5.1 era) through `check.py` after adding receipt footers, a recheck and an audit heading: passes and promotes; a dangling citation and a duplicate receipt each fail as intended.
- `multi_writer` has no open-swarm run yet. A multi-agent product trace (10 research dimensions, 9 chapters in 4 dependency rounds, 1 review, 1 fix pass, 1 citation renumbering pass) informed the design; its private corpus must not be copied into the skill.
- Maintenance fixtures: `evidence/working-set.md`, `evidence/holdout-set.md`, `evidence/findings-log.md`. No formal holdout run has happened; do not claim generalization.

## Quota-safe iteration ladder (skill development)

Default to `replay` whenever a saved corpus can test the change; a request to improve, debug, compare, or rerun the skill does not authorize `refresh` or `fresh` search. Climb only when the current tier cannot test the change:

1. **Static check** — run `scripts/check.py` on saved runs and inspect instructions and state transitions (no agents, no search).
2. **Offline replay** — test routing, audits, synthesis, reviewer behavior, and failure detection against saved traces/evidence without network search.
3. **Targeted refresh** — run only the approved queries for facts whose staleness could change the result.
4. **Fresh milestone benchmark** — one explicitly approved end-to-end run after a meaningful batch of changes.

Workflow and historical failure evidence remain valid when a policy fact ages; refresh current policy, price, deadline, or availability only before relying on it in a present-day recommendation, and preserve the old snapshot for regression comparison.

## Change rules

Any change to the stage names, exit artifacts or `state.json` fields must update `SKILL.md`, `scripts/check.py` and this file together. Add a dated line to `SOURCES.md` for provenance or version changes.

## Boundary with evidence-review

open-swarm produces evidence and reports and proves the process left the right files. evidence-review supplies judgement methods: admission checks, directness, review, jury, decision-support audit. Stage references point to it; it points back only for parallel source gathering. Dependency is one-way, and each stage keeps an inline fallback so open-swarm works alone. Keep this rationale out of SKILL.md: the executing agent only needs the stage-level pointers.
