# Portable harness contract

Read before planning. Map open-swarm's semantic obligations to your host runtime's primitives.

## Portable terms

- **coordinator** — owns scope, integration, recommendations, and final handoff;
- **executor** — any independently invoked worker, subagent, process, thread, or remote job;
- **execution receipt** — an opaque record proving that an executor was invoked (synchronous tool result, task/thread ID, process record, or runtime event);
- **artifact locator** — a stable place holding the lossless result (relative file, object-store key, database record, or captured structured return);
- **completion evidence** — either a successful synchronous return or an observable terminal-success state;
- **adapter** — the harness-specific mapping from these terms to available primitives.

`state.json` stores execution receipts as opaque strings under `receipts`, `workers[].receipt`, and `writers[].receipt`. Record a receipt only from an executor that reached a terminal state and produced its assigned artifact; a failed spawn's receipt proves nothing, so dispatch again and record the new receipt.

## Required capability gate

Before fan-out, confirm that the adapter provides all five capabilities:

1. independent executor invocation;
2. isolated task context or scope boundaries;
3. lossless result capture at a stable artifact locator;
4. observable completion evidence;
5. coordinator-only authority over integration and final recommendations.

If any required capability is absent, fall back to a single-agent workflow; you MUST NOT emulate missing runtime guarantees with prompt wording, because prose cannot enforce isolation, lossless capture, or observable completion.

## Mapping common runtimes

Map by capability:

| Runtime shape | Executor | Execution receipt | Notes |
|---|---|---|---|
| Harness subagents (spawn/await) | one subagent per task card | the spawn/result record or task ID | Disable nested spawning where the host allows; the task card forbids delegation. |
| Agent teams / shared task lists | one teammate per task card | the teammate's task or thread ID | Turn off teammate-to-teammate messaging and task claiming for research workers; otherwise rely on runtime-enforced coordination guarantees (see Coordination boundary). |
| Workflow or job engines | one job per task card | the job/run ID | Capture the structured return at the artifact locator (a queued job is not completion evidence). |
| Any other | any independent invocation | any opaque proof of invocation | If any of the five required capabilities is missing, fall back to a single-agent workflow. |

Record the chosen mapping and its uncertainties in `plan.md` using capability semantics, keeping `state.json` receipts opaque rather than hard-coding vendor product names.

## Optional capabilities and fallbacks

| Capability | If available | If absent |
|---|---|---|
| concurrency/capacity introspection | respect reported free capacity | start conservatively and expand only after observed healthy completion |
| cancellation | cancel a timed-out executor | exclude late output from frozen evidence and record the anomaly |
| per-executor tool restrictions | enforce replay/refresh permissions in runtime | state that restrictions are advisory and audit receipts |
| durable resume/events | reconcile from runtime state | reconstruct only from receipts and immutable artifacts |
| direct executor messaging | leave disabled for the portable core | no loss; briefs are one-shot and self-contained |
| shared filesystem | let executors write assigned files | capture the exact structured return into the assigned local artifact without semantic rewriting |

Require harness completion evidence (not merely a file appearing on disk) and a durable artifact (not a chat notification); a successful synchronous structured return satisfies both when persisted losslessly.

## Coordination boundary

The portable core uses a star topology, immutable per-executor outputs, and one integration owner. If a harness adds mesh communication, shared task claiming, concurrent writes, or competing resource ownership, the runtime provides versioning, idempotency, locks/leases, commit rules, and termination detection; you MUST NOT claim those guarantees from prompt prose alone, because prompts cannot prevent race conditions or lost writes.

## Reference filesystem adapter

The bundled validator uses a local run directory and relative artifact paths as one reference adapter. Another harness can use another durable store, provided it materializes an equivalent validation bundle before claiming `done`.

Run `scripts/check.py` when local Python and files are available, or an equivalent deterministic adapter validator. Without a deterministic validator, deliver the run as `partial`; you MUST NOT let coordinator prose promote a run to `done`, because unvalidated prose cannot certify stage artifacts.
