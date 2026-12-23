# Dispatching reviewers

Dispatch each seat as a fresh, un-forked session through the host's built-in subagent/thread tool. When distinct model families are needed and the host runtime cannot run them directly, use a configured cross-family dispatcher or external agent runner available in the environment; select concrete models and effort parameters from the runtime's current capabilities rather than hardcoded slugs.

## Isolated task workspace

Create an isolated working directory per seat in the system temporary directory by default (outside the main project tree), define allowed inputs and the output contract before dispatch, and copy required originals into that directory. When a seat evaluates a git revision, pass a frozen commit, tag, or clean worktree rather than live uncommitted state. When a seat does not share this machine's filesystem, embed the frozen pack in the task prompt and save the returned report as that seat's canonical artifact.

## Batch launch and recovery

Launch all independent seats in the current concurrency-budgeted batch before waiting; completion order does not matter. Give each seat a clear one-line task title so threads remain auditable. Treat a seat that pauses to ask a question as `needs-attention`, never as complete.

If a dispatch call drops mid-flight (transport lost, outcome uncertain), inspect external state first — running processes, output files in each task directory, and active thread lists — and retry only seats that never landed. You MUST NOT blind-retry a dispatch that may already be running, because duplicate writers can clobber artifacts and waste budget.

## Seat independence and reporting

Verify blindness from the dispatch record (a fresh un-forked session, inputs stripped of earlier conclusions and scores, and an isolated working directory) rather than from a separate window alone or the seat's restatement of the rule.

Each seat sees only its declared inputs. Record each seat's requested and observed model family from dispatch receipts or thread metadata rather than model self-report, marking unavailable model identity as `unknown`. Assess model-family diversity from underlying models rather than wrappers. When no independent dispatch tool is available, report the dependency gap instead of reviewing inline as if independent.
