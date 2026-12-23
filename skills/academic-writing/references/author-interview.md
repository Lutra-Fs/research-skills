# Author interview

Use when a stage meets an author-only item, the mode is `cowrite`, or `defer` reaches its closing interview. The author supplies decisions and personal content; resolve factual questions yourself from search, the brief, or sources.

## Running an interview

1. Group open questions into one numbered round with a recommended answer for each so the author can reply "agree" or adjust. Use the `grilling` skill when installed; otherwise follow the same format directly.
2. Ask only what the author must decide. Hold follow-up questions that depend on an earlier answer for a later round.
3. Ask a blocking `wait` (`wait --block`) in its own round as soon as it is logged, in every mode; wait for the answer before running later stages.
4. Log every answer with `wlog.py answer <wN> "<answer>"` for a `wait`, or `wlog.py note` for a decision made in the round. Route any answer that changes a requirement back to `requirements.md` through `brief`.

## What to ask, by stage

| Stage | Ask only about | Recommended answer comes from |
|---|---|---|
| `question` | which candidate question or thesis to commit to; scope the author wants to exclude | the option the corpus can answer best |
| `argue` | the strongest counterevidence the author accepts or rejects; which claim to hold back | the claim ladder in `argument-map.md` |
| `draft` | stance, voice and emphasis where the brief leaves a choice | the rubric descriptors |
| any | experience, reflection, a group decision, submitting with a known unmet requirement | none: ask open, do not suggest content |

## Closing a `defer` run

1. Run `status`; treat each open `wait` as one interview item and merge duplicates.
2. Interview the author in rounds.
3. Apply answers with targeted edits, then run `build`, `check` and `review` on the completed candidate (any later edit changes the hash and invalidates those verdicts).
4. Close the run only when `status` shows no open waits, or remaining ones are named as limitations in the final gate.

## Personal and reflective content

Experience, reflexive positions, and group choices exist only in the author's head. Draw them out with questions and arrange the author's own words; you MUST NOT supply a plausible experience to fill a gap, because fabricated reflection violates academic integrity. Leave unanswered sections as a `wait` and carry the limitation in the gate.

Keep preparatory plans, checklists, and intended actions separate from enacted events: ground reflective and placement claims strictly in contemporaneous notes, reflection drafts, or official reports.

Before closing a reflective section, audit it sentence by sentence against the author's answers: check prior-belief claims with "did you hold this before the course?" and change claims with "what changed it, and when?". Replace any unstated dramatic arc with the author's actual arc (an intuition, the framework that named it, and the gap that remains), and keep the reflection retrospective (evaluating what the task or placement showed) unless the brief asks for future plans. Done when every reflective sentence traces to an answer in the interview record or contemporaneous source.
