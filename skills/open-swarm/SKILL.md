---
name: open-swarm
description: "Parallel multi-agent research workflow with independent partitions, frozen evidence pack, and independent review."
license: MIT
disable-model-invocation: true
metadata:
  version: "0.9.2"
---

# open-swarm

Domain-neutral, auditable multi-agent research pipeline with explicit stage artifacts, harness execution receipts, and independent verification.

## Requirements language

In this skill and its references, `MUST`, `MUST NOT`, `SHOULD`, `SHOULD NOT`, and `MAY` carry BCP 14 meanings ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) only when capitalized. Ordinary workflow steps use plain English. Machine-parsed formats use ABNF ([RFC 5234](https://www.rfc-editor.org/rfc/rfc5234)) with `%s` for case-sensitive literals ([RFC 7405](https://www.rfc-editor.org/rfc/rfc7405)); any rule left undefined in a grammar is free text understood by its name, and JSON structures follow [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259).

## Stage pipeline

```text
planned → collected → frozen → drafted → reviewed → done
```

Each stage writes its exit artifacts into `<run-dir>`. `state.json` records the claimed stage; `scripts/check.py` verifies all files up to that stage and is the sole writer of `done`:

| Stage | Coordinator action | Exit artifacts | Read first |
|---|---|---|---|
| `planned` | Map harness, choose evidence mode, write task cards, pass fan-out gate | `request.md`, `plan.md`, `gate.md` (`Decision: PASS`) | `harness-contract.md`, `evidence-budget.md`, `research-stage.md` |
| `collected` | Run one-shot workers in parallel (each writes one artifact + receipt footer); at most one refill wave | `evidence/P*.md` | `research-stage.md` |
| `frozen` | Close evidence intake; build source registry, conflicts, gaps, insights | `evidence-pack.md` | `research-stage.md` |
| `drafted` | Write report in chosen mode (+ decision audit when making a consequential recommendation) | `final.md` (+ `outline.md`, `chapters/`, `decision-audit.md` as required) | `report-stage.md` (+ `multi-writer.md` / `evidence-review`) |
| `reviewed` | Separate executor audits `final.md` against `evidence-pack.md`; fresh executor rechecks after `FIX` | `review.md` (+ `review-recheck.md` after `FIX`) | `report-stage.md` |
| `done` | Verify and promote | `state.json` updated by `check.py --promote` | — |

```bash
python3 "<SKILL_ROOT>/scripts/check.py" <run-dir>            # verify through claimed stage
python3 "<SKILL_ROOT>/scripts/check.py" <run-dir> --promote  # promote reviewed -> done
```

Read each stage reference when that stage begins. If a required stage cannot be reached, leave `state.json` at the last verified stage and report the exact blocker (you MUST NOT report the run as complete, because an unverified stage leaves the process audit incomplete). `check.py` verifies process artifacts only; claim accuracy belongs to the independent reviewer.

## Run directory and `state.json`

Layout: `request.md`, `plan.md`, `gate.md`, `evidence/P1.md…` (refills `P2R1.md…`), `evidence-pack.md`, `outline.md`, `chapters/C1.md…`, `decision-audit.md` (if required), `draft-pre-review.md`, `final.md`, `review.md`, `review-recheck.md`, `state.json`.

`state.json` (`schema_version: 4`): `state`, `history`, `evidence_mode`, `search_budget`, `search_used`, `coordinator_queries`, `report_mode`, `high_stakes`, `receipts` (`gate`, `reviewer`, `recheck`), `workers` (`id`, `file`, `receipt`, `queries`), `writers` (`file`, `receipt`), `runtime_anomalies`.

## Invariants

1. **Leader-only integration:** Workers research, draft one bounded chapter, or review; only the coordinator merges evidence and finalizes.
2. **One-shot artifact delegation:** Give each executor a self-contained task card and one owned artifact. Accept work only with a harness receipt plus a valid artifact (start a fresh executor with a corrective brief for repairs).
3. **No worker mesh:** Unless the host runtime supplies formal coordination guarantees (`references/harness-contract.md`), workers MUST NOT message or delegate to each other, because uncoordinated mesh execution breaks artifact immutability and auditability.
4. **Evidence over chain-of-thought:** Request findings, source support, caveats, and calculations from workers.
5. **Source-grounded truth:** Evaluate source independence, directness, and applicability (worker consensus alone establishes no claim).
6. **Exact deliverable fidelity:** Preserve every requested option count and output shape; omit recommendations when only evidence was requested.
7. **Immutable worker artifacts:** Each executor writes only its assigned file; finished worker files stay immutable (corrections land in refill artifacts or `evidence-pack.md`).
8. **Receipted execution:** Agents MUST NOT claim a worker, refill, writer, or review executed without a harness execution receipt, because unreceipted prose cannot prove independent execution; record all runtime anomalies.
9. **Budgeted opt-in search:** Reuse local evidence (`replay`) by default; fresh/refresh web searches require explicit approval and a positive query cap (`references/evidence-budget.md`).

## Fan-out gate

| Partition shape | Use when | Units |
|---|---|---|
| **By question** | Heterogeneous investigation | Distinct questions with distinct source bases |
| **By item shard** | Uniform task over many items | Disjoint shards, shared output schema, mechanical merge |
| **By perspective** | Multiple lenses on one material | Route to `evidence-review` jury instead of `open-swarm` |

Fan out only after a separate gate reviewer writes `Decision: PASS` confirming: ≥2 units of one shape, every unit starts independently, zero filler/renamed siblings, and estimated critical-path latency (plus any single-agent impossibility such as context/state isolation) outweighs merge and verification cost. Name the critical-path unit; split an oversized outlier only if independence survives, otherwise disclose its serial latency. On `REJECT` or when no independent reviewer exists, you MUST NOT fan out (use a single-agent workflow), because unreviewed fan-out risks serial collapse and wasted search budget, and `check.py` rejects runs without an independent gate `PASS`.

Defaults: 3–5 initial partitions (hard cap 8 unless user expands; shard long lists across existing workers). Start 2 search-heavy workers first when sharing a retrieval service and expand after a healthy wave; on repeated rate-limit/quota errors, stop expanding and mark affected partitions `partial`.

## Handoff

Return the Markdown deliverable (render to other formats via the owning document skill) plus a compact process ledger: worker outcomes (completed/partial/failed), refills, report mode, reviewer/recheck receipts and verdicts, `check.py` result, runtime anomalies, unresolved gaps, and assumptions. Use `evidence-review` when available for independent audits, juries, and mandatory decision audits.
