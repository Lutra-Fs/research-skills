---
name: academic-writing
description: "Guide an assessed academic assignment from brief to marker feedback through gated stages."
license: MIT
disable-model-invocation: true
---

# Academic Writing

Gated stage pipeline for assessed or scholarly writing (5 pre-submission stages + post-grade `feedback`). Each stage has one completion gate and logs its status to `writing-log.md` via `scripts/wlog.py`.

## Requirements language

In this skill and its references, `MUST`, `MUST NOT`, `SHOULD`, `SHOULD NOT`, and `MAY` carry BCP 14 meanings ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) only when capitalized. Machine-parsed tokens use ABNF ([RFC 5234](https://www.rfc-editor.org/rfc/rfc5234)) with `%s` for case-sensitive literals ([RFC 7405](https://www.rfc-editor.org/rfc/rfc7405)); a rule left undefined is free text understood by its name.

## Start

1. Read the workspace `AGENTS.md` to locate briefs, rubrics, drafts, submissions, and the owning institution workflow skill, if any.
2. Run `python3 "<SKILL_ROOT>/scripts/wlog.py" status` in the assignment directory to inspect latest stage gates, current build hash, stale verdicts, and next stage (shorthand `wlog.py` below refers to this full command).
3. Enter the named stage (e.g. `/academic-writing review`) or the next stage reported by `status` (new assignments start at `brief`). Status-only requests return current stage, gate, and next action.

## Stage pipeline

| Stage | Read | Gate: done when |
|---|---|---|
| `brief` | `references/brief.md` | Every brief, rubric, and submission requirement has a `requirements.md` row with source and verification method |
| `plan` | `references/plan.md` (+ `references/question-multi-dataset.md` for multi-dataset choice) | One corpus-tested question/thesis with confirmed focus, full-text sources with roles, one exported bibliography, and a calibrated claim-to-evidence map fitting the word budget are recorded in `argument-map.md` |
| `draft` | `references/draft.md`, `references/style.md` | Every mapped section has prose, every claim resolves to the bibliography, and post-edit verification passed after any prose pass |
| `check` | `references/check.md` (+ `references/latex-build.md` for LaTeX) | `wlog.py build <file> --words N` ran on the rendered artifact and every matrix row is verified or `n/a` against that build hash (any unmet hard requirement → `BLOCKED`; `--no-render` caps at `PASS WITH LIMITATION`) |
| `review` | `references/review.md` (+ `references/band-gap.md` if stuck one band below target) | Every criterion has a descriptor-anchored score, the cold-reader gate passed on multi-section work, and no confirmed surviving material defect remains (parked defects keep recorded consequences and set `PASS WITH LIMITATION`) |
| `feedback` | Institution skill's feedback guide | Every marker comment has a `(comment, next-task change, check)` row; predicted vs. actual criterion marks are saved to memory (`wlog.py note` if no memory tool) |

Conditional references: `references/author-interview.md` (author-only items or `cowrite`/`defer` interviews), `references/group-work.md` (group/media tasks), `references/delegated-drafting.md` (delegating drafting or independent sub-tasks to another agent).

End every stage by logging its gate and quoting the logged line in chat:

```bash
python3 "<SKILL_ROOT>/scripts/wlog.py" gate review "PASS WITH LIMITATION" "C3 capped at D: no primary data; parked"
```

```abnf
gate-state = %s"PASS" / %s"PASS WITH LIMITATION" / %s"BLOCKED" / %s"NOT APPLICABLE"
```

- `PASS`: exit criteria met; continue.
- `PASS WITH LIMITATION`: named uncertainty recorded; downstream stages make no claim depending on it.
- `BLOCKED`: missing or contradictory hard requirement; resolve or narrow scope and record.
- `NOT APPLICABLE`: stage omitted with reason (e.g., when no explicit rubric exists, you MUST NOT invent criteria or marks).

## Collaboration modes

Set once at the end of `brief` via `wlog.py mode <name> "<why>"` after reading AI-use rules (if the brief forbids agent-written text, only `cowrite` is available). A mode change mid-assignment is a new `mode` entry with the reason.

| Mode | Author stops | Use when |
|---|---|---|
| `auto` | Blocking `wait` or irreversible action only; other author-only items stay `wait` (final gate ≤ `PASS WITH LIMITATION`) | Own research or literature review permitted by brief |
| `cowrite` | At `plan` (question/calibration), `draft`, and every author-only item | Author wants to co-shape thinking |
| `defer` | Blocking `wait` immediately; otherwise one batch interview after `draft` and before `check` | Default when brief permits a full first pass |

## Decision and authority rules

- **Settle domain/detail choices directly:** Resolve from the brief, sources, or search, log via `wlog.py note "<decision>: <basis>"`, and continue. In `auto` mode, do the same for open analytical choices delegated by the brief (`wait --block` still applies to the author-only items below).
- **Author-only items (`wlog.py wait`):** Log with `wait` (or `wait --block` when downstream stages depend on an undelegated choice such as thesis, scope, or anchor case) for:
  1. outward or hard-to-undo actions (submitting, sending, posting, replacing files outside authorized scope);
  2. content existing only in the author's head (personal experience, reflexive stance, student/group choice, submitting with a known unmet requirement);
  3. missing required inputs absent from disk and course site.
- **Edits & review scope:** Apply reviewer findings when the request includes fixing; keep review-only requests read-only. For authorized draft edits, work in place with backup/version history within the brief's AI-use limits. You MUST obtain explicit authorization covering the exact action and file scope before any outward action or destructive replacement.

## Assignment folder artifacts and ownership

| File | Role | Edit rule |
|---|---|---|
| `writing-log.md` | Append-only ledger of gates, builds, notes, waits | Append via `wlog.py` only (you MUST NOT edit prior entries, because the log is an append-only audit trail; log superseding decisions as new entries) |
| `requirements.md` | Requirements matrix (`assets/requirements-template.md`) | Written by `brief`; later stages update `Status` only |
| `argument-map.md` | Question, evidence handoff, thesis, claim-evidence map, budgets (`assets/argument-map-template.md`) | Written by `plan` via targeted edits |
| Review report | Scorecard & findings (`assets/scoring-report.md`) | One new file per reviewed build, named with first 8 chars of build hash |

- **AI-use compliance:** Apply the brief's actual AI-use conditions at every stage (`references/brief.md` records them).
- **Targeted edits:** Update work products with targeted edits; you MUST NOT rewrite whole files from memory, because full rewrites drop verified details and citations. Apply edits to one file one at a time, each against the file's current content: concurrent edits to one draft overwrite each other and leave both versions of a sentence.
- **Hash-bound verdicts:** `check` and `review` verdicts bind to the recorded build hash; any edit to the candidate invalidates them until `check` (including `wlog.py build`) and `review` rerun.
- **Owner delegation:** Delegate specialized work to owning skills: `literature-review` (screening/synthesis), `literature-cli` (search/full text/`literature.sqlite`), `zotero` (library/export), `sepia` or the installed prose/cadence skill (optional prose passes), `evidence-review` (panels/adjudication). If an owner skill is absent from host discovery, check the host's installed skills directory (or sibling folders in the same skills repository) for `<owner>/SKILL.md`; if absent on disk, stop and report the missing owner.
