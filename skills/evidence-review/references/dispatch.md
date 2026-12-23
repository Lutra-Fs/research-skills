# Dispatching reviewers

Dispatch each seat through the host's built-in subagent/thread tool: one fresh subagent per seat. For a seat requiring a model family the host runtime cannot run, dispatch it through `t3` (below).

Create an isolated worker task directory in the system temporary directory by default (outside the main project tree), pass it as the worker's working folder, and define allowed inputs and the output contract before dispatch. When the worker does not share this machine's filesystem, embed the frozen pack in the task body and save the returned review as that seat's artifact.

Launch all independent tasks in the current concurrency-budgeted batch before waiting; wait order does not matter. If a dispatch call dies mid-flight (transport lost, outcome uncertain), inspect external state first — worker processes, output artifacts in each task `cwd`, and thread lists/turns — and retry only seats that never landed; you MUST NOT blind-retry a dispatch that may already be running, because duplicate writers can clobber artifacts and waste budget.

## Cross-family seats through t3

```sh
t3 thread start <task-dir> "<Task: ...>" --provider <driver> --model <slug> [--option <id=value>] --wait --json
```

- Register the task directory first (`t3 project add <dir>`).
- Pass `--provider` and `--model` together; pass repeatable `--option <id=value>` for effort/model options (requires `--provider` and `--model`; e.g., Codex `reasoningEffort=high`, Claude `effort=high`).
- Pass `--worktree <ref>` when a seat needs a frozen git branch, tag, or commit instead of live state.
- Exit `0` prints `{threadId, status, reply, error}`; exit `1` = run failed; exit `2` = seat asked a question and is waiting (unattended batches treat exit `2` as needs-attention, never done).
- Steer or resume a seat with `t3 thread send <threadId> "<message>" --wait --json` (pass `-` as `<message>` to read from stdin).
- The message's first line becomes the thread title in the T3 app unless `--title` is set — lead each task with `Task: <one sentence>` so the jury stays auditable.
- Model slugs live in `~/.t3/userdata/model-manifest.json` (`manifest.currentModels`, keyed by driver: `codex`, `claudeAgent`, `antigravity`). Slug sets drift: read the manifest at dispatch time and probe a driver with a one-line thread before spending a full seat on it.

## Seat independence and reporting

Verify blindness from the dispatch record (a fresh, un-forked session, inputs stripped of earlier conclusions and scores, and an isolated working folder) rather than from a separate window alone or the seat's restatement of the rule.

Each seat sees only its declared inputs. Record each seat's actual model family and prior exposure; assess model-family diversity from dispatched models and input independence from supplied context, reporting unavailable model identity as unknown. With no independent dispatch tool (neither a host subagent/thread tool nor `t3`), report the dependency gap instead of reviewing inline as if it were independent or falling back to a one-shot CLI.
