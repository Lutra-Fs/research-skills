---
name: literature-review
description: "Rapid literature-review workflow: frame PICO/SPIDER strands, screen and select sources with roles, appraise evidence, and synthesise."
license: MIT
disable-model-invocation: true
---

# Literature review

Run a **rapid review**: PRISMA screening discipline without a registered protocol or flow diagram. `literature-cli` executes every search, fetch, and SQLite command; this skill governs framing, selection, appraisal, and synthesis.

## Requirements language

In this skill and its references, `MUST`, `MUST NOT`, `SHOULD`, `SHOULD NOT`, and `MAY` carry their BCP 14 meanings ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) only when capitalized. Ordinary workflow steps use plain English. Machine-parsed strings use ABNF ([RFC 5234](https://www.rfc-editor.org/rfc/rfc5234)) with `%s` for case-sensitive literals ([RFC 7405](https://www.rfc-editor.org/rfc/rfc7405)); a rule left undefined in a grammar is free text understood by its name.

## Hand-offs

- **Assessed assignment:** `academic-writing` owns lifecycle and prose; take its question and strands, return selected sources with roles, weights, and full-text status. Brief source limits override the default budget below.
- **Standalone prose:** Polish with `sepia`, then recheck every claim against the underlying sources.
- **Parallel research:** When the question splits into 3+ independent strands whose selected sources would exceed 18, suggest `/open-swarm` for the user to launch.
- **NotebookLM:** Use `nlm-skill` only for corpora of 10+ sources; verify every RAG output against source text ([`references/workflow-nlm.md`](references/workflow-nlm.md)).

## Workflow

1. **Frame:** Formulate the question with PICO (SPIDER for qualitative questions) and split it into 2–4 substantive evidence strands (exclude formatting/presentation rubric items from strands; see [`references/search.md`](references/search.md)).
2. **Search:** Run one targeted query per strand into `<PROJECT>/literature.sqlite`. Record which providers answered or failed and the date window (default: last 10 years; older seminal works enter with role `context`).
3. **Screen:** Filter against stated eligibility criteria. Record every selection with `lit select <ID> --reason "<selection-reason>" --project "<PROJECT>"` and every exclusion with `lit exclude <ID> --reason "<reason>" --project "<PROJECT>"`:

   ```abnf
   selection-reason = role ": " claim-scope
   role             = %s"anchor" / %s"support" / %s"counter" / %s"context"
   ```

4. **Acquire full text:** Run `lit acquire --selected --project "<PROJECT>"`; verify availability from files on disk (`lit files --selected --project "<PROJECT>"`).
5. **Appraise:** Weight each source against the specific claim it supports using the evidence hierarchy and GRADE criteria (design, risk of bias, directness). Deep-read the 3–5 `anchor` sources into a reading record and matrix the rest ([`references/evidence.md`](references/evidence.md)).
6. **Synthesise:** Write a thematic narrative synthesis (produce an annotated bibliography only when explicitly requested). Formatting, LaTeX, BibTeX, and citation styles live in [`references/output-formats.md`](references/output-formats.md).

## Done when

- Every selected record carries a `selection-reason` matching the ABNF above.
- Every central, numerical, quoted, or disputed claim is verified in a full-text file on disk.
- Candidate, selected, and cited counts are reported separately.

## Source budget and full-text ladder

Select to **saturation within a cap**: **8** (short answer), **12** (standard review), **18** (long review). An explicit brief or user count overrides the cap; state any assumed cap.

When a selected source lacks a usable full-text file, step down this ladder and stop at the first rung that holds (replacements must still satisfy brief constraints; verify peer review from the journal or PDF front matter, because repository hosting alone does not attest peer review):

1. Obtain another lawful copy (`literature-cli`).
2. Substitute a stronger available source for the same claim.
3. Narrow the claim, or demote `anchor` to `context`.
4. Restrict to background context, visibly marked `abstract-only`.
5. Ask the user for the PDF.

## Integrity boundaries

- **Traceability:** You MUST verify every cited source, DOI, quotation, statistic, and page number against a verified record or full-text file read in the session, and MUST NOT fabricate citations or extrapolate findings from titles or snippets.
- **Abstract-only limit:** You MUST NOT rest a central, numerical, quoted, or contested claim on an `abstract-only` source, because abstracts omit methods, limitations, and effect caveats.
- **Balanced evidence:** Retain negative, null, and conflicting findings that test the thesis; match claim strength to evidence weight.
- **Review label:** Label the output a **rapid review**; use **systematic review** or **scoping review** only when every required stage of that formal protocol executed.
