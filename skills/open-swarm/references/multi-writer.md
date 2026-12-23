# Multi-writer reports

Read only when `report_mode` is `multi_writer`. It adds dependency-ordered chapter writing, a merge, and a citation renumbering pass to the single-writer flow (informed by a multi-agent run with ten research dimensions, nine chapters across four rounds, one review, one fix pass, and one renumbering pass). Because this mode has not yet been exercised by an open-swarm run, treat it as an unverified plan.

## When it earns its cost

Use `multi_writer` only when all hold: at least three chapters need distinct evidence slices or outline sections; the dependency graph lets several chapters start together; and one writer would be a real latency or context bottleneck. When chapters share one decision model, use `single_writer`.

## 1. Outline with dependencies

`outline.md` lists every chapter with its purpose, length, the evidence IDs it may use, and the chapters it depends on. Chapters needing another chapter's route design or recommendation come later. The coordinator owns the executive summary, final recommendation, transitions, and Red Team placement unless a chapter explicitly owns one.

## 2. Write in rounds

Group chapters into rounds by dependency: chapters with no unwritten predecessor go together; the next round starts only after its predecessors exist. Give each writer only its chapter card, the frozen evidence it may use, the predecessor chapters it needs, and its output path:

```text
Write only the assigned chapter file. Use only frozen evidence. Preserve claim and
source IDs exactly as `[Pn-Sm]`; do not renumber or invent keys. Mark fact,
inference, condition and unresolved assumption. Do not retrieve new evidence,
delegate, rewrite another chapter, or make the final recommendation unless your
chapter owns it. This is a one-shot task: the chapter artifact, or a losslessly
captured structured return, is the result; a notification is not.
```

Record each writer in `state.json` `writers` with its chapter file and execution receipt. When a writer returns text instead of writing the file, the coordinator captures it verbatim into the assigned file.

## 3. Merge and renumber citations

1. Assemble chapters in outline order into `final.md`; the coordinator writes transitions, the summary, and the recommendation.
2. Keep citations as `[Pn-Sm]` keys through the whole merge so globally unique worker-namespaced keys prevent chapter-local numbering collisions.
3. If the output format needs numbered references, convert at the very end with one mechanical pass over `final.md` using a key-to-number map built from `evidence-pack.md`. Write plain `[N]` markers (`check.py` rejects footnote-style `[^N]` and `[^N^]` markers). Confirm zero `[Pn-Sm]` keys remain unresolved against the map, and spot-check at least 20 markers (or all markers if fewer) against the reference list. A dedicated one-shot executor can run this pass while the coordinator verifies the counts.
4. `check.py` fails `drafted` when any `[Pn-Sm]` citation lacks an evidence definition or any footnote-style marker (`[^N]` or `[^N^]`) remains:

```abnf
rejected-footnote = "[^" 1*DIGIT ["^"] "]"
```

## 4. Review

Return to `report-stage.md` section 4, and also ask the reviewer to check chapter seams, repeated material, and contradictions across rounds. Apply fix-list edits as coordinator, or dispatch one fresh one-shot executor with the exact edit list for a large mechanical repair.
