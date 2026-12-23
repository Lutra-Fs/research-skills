---
name: academic-writing
description: "Guide an assessed academic assignment from brief to marker feedback through gated stages."
license: MIT
disable-model-invocation: true
---

# Academic Writing

Gated stage pipeline for assessed or scholarly writing. Each stage has one completion gate (with rules inline or in its reference file) and logs its gate status to `writing-log.md` via `scripts/wlog.py`.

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
| `question` | Inline below (+ `references/question-multi-dataset.md` for multi-dataset choice) | One corpus-tested question/thesis is recorded with mapped matrix rows, required evidence types, and confirmed focus |
| `evidence` | Inline below (`literature-review`, `literature-cli`) | Every central or contested claim has a full-text source with role, abstract-only background sources are marked, and bibliography is one exported file |
| `argue` | `references/argue.md` | Claim-to-evidence map covers every criterion and section word budgets fit the permitted total under the brief's counting rule |
| `draft` | `references/draft.md`, `references/style.md` | Every mapped section has prose, every claim resolves to the bibliography, and post-edit verification passed after any prose pass |
| `build` | Inline below (+ `references/latex-build.md` for LaTeX) | `wlog.py build <file> --words N` ran on the rendered artifact with `--rendered` or `--no-render` reason (also logs `gate build`) |
| `check` | `references/check.md` | Every matrix row is verified or `n/a` against the current build hash (any unmet hard requirement → `BLOCKED`) |
| `review` | `references/review.md` (+ `references/band-gap.md` if stuck one band below target) | Every criterion has a descriptor-anchored score, the cold-reader gate passed on multi-section work, and no confirmed material defect remains (parked defects keep recorded consequences and set `PASS WITH LIMITATION`) |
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

## Inline stage rules (`question`, `evidence`, `build`)

- **`question`:** Separate candidate options, feasibility checks, and author/group choice, recording the chosen question/thesis, mapped matrix rows, required evidence types, and confirmed focus in `argument-map.md`. Test answerability and pre-committed stance against the real corpus/dataset within the word budget; reframe thin critical-review intersections as two evidence-supported strands meeting in implications (education essays take one theoretical backbone with other theories as tools). Treat an approved RQ as necessary but not sufficient for focus alignment: on a secondary dataset or non-default framing, confirm the marker's expected focus early and treat prior feedback like `"link to RQ unclear"` as a focus-alignment risk. Route discipline-specific practice artifacts (e.g., lesson plans) to the relevant domain skill and institution guide.
- **`evidence`:** Turn rubric-backed question parts into evidence strands (excluding design/presentation criteria), inspect existing verified sources first, and delegate screening/full-text to `literature-review` (read its `SKILL.md` directly since it is manual) and `literature-cli`, logging corpus state, roles, weights, transfer limits, full-text status, and counterevidence into `argument-map.md`. For data tasks, pin the exact dataset file version, variables/excerpts, and computation; match source distribution and record generation for permitted synthetic data. Export the bibliography once from the reference manager (post-process per `references/latex-build.md`, or fall back to `literature-cli` JSONL with `PASS WITH LIMITATION`); derive any split section reference exports from that same verified corpus and exclude uncited/unread items. Treat NotebookLM syntheses as `argue` input (never draft prose), restrict `abstract-only` sources to background, separate document identity and DOI resolution from indexing status (absence from Crossref, DataCite, or DOAJ does not by itself invalidate a resolvable article), and keep practice frameworks (e.g., AITSL) in implications when justification requires peer-reviewed journals.
- **`build`:** Render with the workspace's owner (`references/latex-build.md` for LaTeX; document skill for DOCX) using the required template/cover sheet; copy to a working file before rendering if the author's source file is open/locked or newer. Visually inspect headings, tables, figures, formulas, references, and page breaks (DOCX text extraction flattens formulas and skips images), count words under the matrix convention, and run `wlog.py build <file> --words N --rendered` (or `--no-render "<why>"`) to hash the artifact and log `gate build`. Earlier builds stay where workspace `AGENTS.md` files them.

## Collaboration modes

Set once at the end of `brief` via `wlog.py mode <name> "<why>"` after reading AI-use rules (if the brief forbids agent-written text, only `cowrite` is available). A mode change mid-assignment is a new `mode` entry with the reason.

| Mode | Author stops | Use when |
|---|---|---|
| `auto` | Blocking `wait` or irreversible action only; other author-only items stay `wait` (final gate ≤ `PASS WITH LIMITATION`) | Own research or literature review permitted by brief |
| `cowrite` | At `question`, `argue`, `draft`, and every author-only item | Author wants to co-shape thinking |
| `defer` | Blocking `wait` immediately; otherwise one batch interview after `draft` and before `build` | Default when brief permits a full first pass |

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
| `argument-map.md` | Question, evidence handoff, thesis, claim-evidence map, budgets (`assets/argument-map-template.md`) | Written by `question`, `evidence`, and `argue` via targeted edits |
| Review report | Scorecard & findings (`assets/scoring-report.md`) | One new file per reviewed build, named with first 8 chars of build hash |

- **AI-use compliance:** Apply the brief's actual AI-use conditions at every stage (`references/brief.md` records them).
- **Targeted edits:** Update work products with targeted edits; you MUST NOT rewrite whole files from memory, because full rewrites drop verified details and citations. Apply edits to one file one at a time, each against the file's current content: concurrent edits to one draft overwrite each other and leave both versions of a sentence.
- **Hash-bound verdicts:** `check` and `review` verdicts bind to the recorded build hash; any edit to the candidate invalidates them until `build`, `check`, and `review` rerun.
- **Owner delegation:** Delegate specialized work to owning skills: `literature-review` (screening/synthesis), `literature-cli` (search/full text/`literature.sqlite`), `zotero` (library/export), `sepia` or the installed prose/cadence skill (optional prose passes), `evidence-review` (panels/adjudication). If an owner skill is absent from host discovery, check the host's installed skills directory (or sibling folders in the same skills repository) for `<owner>/SKILL.md`; if absent on disk, stop and report the missing owner.
