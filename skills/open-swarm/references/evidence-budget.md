# Evidence modes and search budget

Read before planning to reuse existing evidence before spending search quota.

## 1. Select the lowest sufficient mode

| Mode | Inputs | Network search | Use when |
|---|---|---|---|
| `replay` | Local corpus, saved traces, frozen evidence, cached pages, user-provided files | Forbidden; budget `0` | Iterating on prompts, stage order, validation, synthesis, applicability checks, and regressions |
| `refresh` | Replay inputs plus named stale/load-bearing claims | Explicitly approved small global cap | A current fact could change the recommendation, and the saved evidence cannot establish it |
| `fresh` | Newly discovered evidence | Explicitly approved global cap | A new research question or milestone benchmark genuinely needs new coverage |

Default to `replay` whenever a saved corpus can test the current hypothesis. A request to improve, debug, compare, or rerun the skill does not authorize `refresh` or `fresh` search.

## 2. Record the budget before delegation

Set `evidence_mode`, `search_budget`, `search_used`, `coordinator_queries`, and `runtime_anomalies` in `state.json` before the fan-out gate. Record cache inputs and approved refresh targets in `plan.md`.

Rules:

- You MUST NOT run `refresh` or `fresh` network searches without explicit user approval and a positive `search_budget`, and you MUST NOT exceed `search_budget` or borrow/infer extra units, because search spends external quota across initial workers, refills, and retries.
- In `replay` mode, you MUST NOT call web, browser, search, or retrieval tools, because replay tests workflow and synthesis without external spend (`search_budget` and `search_used` stay `0`; `check.py` rejects nonzero values).
- `refresh` requires at least one cache input and one named refresh target in `plan.md`; `fresh` discovers new coverage within the approved cap.
- One search query string consumes one unit even when several share one tool call.
- Update `search_used` immediately after each search response.
- Record a non-negative `queries` count in every `workers` entry matching that worker's `## Worker receipt` (`check.py` requires `coordinator_queries + sum(workers[].queries) == search_used`).
- Refills, reviewer requests, worker failures, and provider retries share the same cap.
- Stop searching when remaining budget hits `0`; mark unresolved claims `stale`, `unknown`, or `partial`.

## 3. Give workers evidence-mode cards

Every task card and worker prompt states:

```text
Evidence mode:
Allowed cache inputs:
Refresh target, if any:
Maximum search queries for this worker:
Write exact search usage and retrieval health in the artifact's `## Worker receipt`:
```

In `replay`, provide cached inputs directly and remove search tools where the adapter permits. In `refresh`, prefer a coordinator-owned targeted lookup followed by offline analysis workers (`Maximum search queries: 0`). In `fresh`, allocate slices from the single global cap; unused slices return to the coordinator. Reconstruct query usage from each artifact's `## Worker receipt` rather than transient worker notifications; a missing or invalid receipt leaves the worker incomplete.

## 4. Quota-safe iteration ladder

For skill development, climb only when the current tier cannot test the change:

1. **Static check** — run `scripts/check.py` on saved runs and inspect instructions and state transitions (no agents, no search).
2. **Offline replay** — test routing, audits, synthesis, reviewer behavior, and failure detection against saved traces/evidence without network search.
3. **Targeted refresh** — run only the approved queries for facts whose staleness could change the result.
4. **Fresh milestone benchmark** — one explicitly approved end-to-end run after a meaningful batch of changes.

Workflow and historical failure evidence remain valid when a policy fact ages; refresh current policy, price, deadline, or availability only before relying on it in a present-day recommendation, and preserve the old snapshot for regression comparison.
