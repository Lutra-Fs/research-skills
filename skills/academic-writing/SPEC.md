# Academic Writing Specification

## Intent

Take one assessed or scholarly piece of writing from brief to marker feedback through gated stages, with an append-only log that makes each verdict traceable to a build hash.

## Scope

In scope: the stage workflow and gates, the three author-collaboration modes, `wlog.py`, the requirements, argument-map and scoring templates, and the LaTeX render/text-extraction pipeline.

Out of scope: scholarly search, synthesis and full-text acquisition (`literature-review`, `literature-cli`), Zotero, prose operations (`sepia`), reviewer panels, course and institution specifics.

## Modes

`auto`, `cowrite` and `defer` differ only in when the agent stops for author-only content, except that a blocking `wait` (a choice later stages build on, which the author has not delegated) stops. In `auto` the delegated analytical choices are decided and noted. They share one stage spine so that gates, the log and `wlog.py` stay single-source. A fourth mode is warranted only if it changes the stage order, not just the stop policy.

The brief's AI-use conditions override mode choice: where agent-written text is forbidden the mode is `cowrite`.

## Maintenance

- 2026-10-10 absorbed the former `latex-doc` skill. Keep the converter and compile templates here as one authoritative pipeline; Git history for `latex-doc/` is the provenance record.
- `references/latex-build.md` is the sole authority for LaTeX rendering and clean-text extraction; `literature-review` borrows it by explicit path, so update that pointer when the path changes.
- Gate rules live in each stage's reference file (`brief`, `plan`, `draft`, `check`, `review`); `SKILL.md` owns stage order and mode table.
- `wlog.py` holds all log state (`gate`, `build`, `note`, `wait [--block]`, `answer`, `mode`). `status` re-hashes the latest build file, maps legacy stage names (`question`/`evidence`/`argue` → `plan`, ignoring legacy `gate build`) so old logs stay valid, and marks downstream stages stale when an earlier stage is re-gated. Waits are numbered by position and closed by `answer`.
- Revision evidence: 2026-10-06 added modes after comparing the skill with the OpenAI and Anthropic skill-creator guides and `skill-writer`: keep the router short, put branch detail in one flat reference, avoid runtime dependence on another skill by name, and keep state in the script.
- Predicted-versus-actual marks go to memory at `feedback` and are searched before `review` predicts (skipped for a fictional unit or without a memory tool); `wlog.py` stays per-assignment.
- Revision evidence: 2026-10-06 methodology review: `defer` now interviews after `draft` so `review` runs once on a complete candidate; stage names in reference headings and cross-references match `SKILL.md`; delegation transport standardised on the host's subagent/thread tool or the configured cross-family dispatcher in `evidence-review/references/dispatch.md`.
- Revision evidence: 2026-12-23 structural cleanup: collapsed the 9-stage spine into 5 pre-submission stages (`brief`, `plan`, `draft`, `check`, `review`) + `feedback` (merging `question`/`evidence`/`argue` into `plan.md` and `build` into `check.md`, with read-time compatibility in `wlog.py`), merged `review-verification.md` into `review.md`, folded `latex-compile-config.md` into `latex-build.md` (keeping engine preference and layout), and retired `draft-diagnostics.md` so de-AI prose operations and cadence audits stay external to `academic-writing`; prose passes remain optional rather than mandatory on every build.
