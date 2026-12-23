# Report stage

Read when evidence is frozen and you are ready to draft.

## 1. Pick the report mode

Record `report_mode` in `state.json`. Research parallelism and writing parallelism are separate decisions; choose `multi_writer` only when chapters are genuinely independent.

| Mode | Use when | Artifacts |
|---|---|---|
| `research_summary` | The user needs findings or a compact answer, not a standalone long report | `final.md` |
| `single_writer` | The report is modest in length, or sections share one decision model or voice | `outline.md`, `final.md` |
| `multi_writer` | At least three chapters are genuinely independent once evidence is frozen and parallel drafting clearly cuts latency | `outline.md`, `chapters/C*.md`, `final.md`; read [multi-writer.md](multi-writer.md) |

## 2. Decision audit (only when a recommendation is requested)

If the deliverable recommends an action or judges a specific candidate's eligibility, set `high_stakes: true` and run the decision-support audit (`evidence-review` `references/decision-support-audit.md` when available) before drafting. Write the result to `decision-audit.md` starting with `Decision: PASS` and including a `## Load-bearing propositions` section (both checked by `check.py`); draft only after it passes. Skip this audit for evidence syntheses, literature reviews, and descriptive comparisons even on consequential topics.

## 3. Outline and draft

For `single_writer` and `multi_writer`, write `outline.md`: audience and objective; each section's purpose and approximate length; the claim and source IDs feeding it; dependency edges between sections; which sections share one voice; where the recommendation and any Red Team section sit; the citation plan.

- `research_summary`: write a concise synthesis from `evidence-pack.md` (and `decision-audit.md` when present).
- `single_writer`: write the whole report from frozen evidence and `outline.md` (you MUST NOT imply chapter workers ran, because `check.py` requires `writers` to be empty outside `multi_writer` and implying parallel drafting falsifies the process ledger).
- `multi_writer`: follow [multi-writer.md](multi-writer.md), then return here for review.

Before review, copy the exact assembled draft to `draft-pre-review.md` so later fixes stay traceable.

## 4. Independent review

Send `final.md`, the frozen evidence, `evidence-pack.md`, and `decision-audit.md` when present to one separate one-shot reviewer. It writes only `review.md` and leaves the report untouched. First non-empty line grammar parsed by `check.py` for `decision-audit.md`, `review.md`, and `review-recheck.md`:

```abnf
audit-decision   = %s"Decision:" *WSP %s"PASS"
review-decision  = %s"Decision:" *WSP (%s"PASS" / %s"FIX")
recheck-decision = %s"Decision:" *WSP %s"PASS"
```

Ask the reviewer to check for:

- unsupported or dangling claims and citation mismatches;
- source hierarchy and circular reporting;
- applicability or eligibility mistakes when the deliverable judges a specific candidate;
- arithmetic and timeline mismatches, and contradictions across sections;
- external outcomes written as controllable actions;
- invented routes or false alternatives, and options that contradict `decision-audit.md`;
- Red Team findings that should change a recommendation;
- missing caveats, gaps or reference entries, and chapter seams in multi-writer drafts.

On `FIX`, apply every required fix yourself, then launch a fresh one-shot reviewer (you MUST NOT send a follow-up to the first reviewer, because continuing the prior thread compromises independent recheck and fails `check.py`'s distinct-receipt check) with the frozen evidence, the fix-list, and the changed sections. It writes `review-recheck.md` starting with `Decision: PASS` or `Decision: FIX`; only `Decision: PASS` completes the stage. If no fresh reviewer is available or the recheck fails, leave `state` at `drafted` and disclose it. For a jury or heavier audit, use `evidence-review` (`single-panel-review.md`, `review-jury.md`, `round2-pack-checklist.md`); without that skill, the single reviewer and list above are the complete protocol (`check.py` verifies only the files and distinct receipts).

## 5. Before you run the checker

Verify:

- every factual claim in `final.md` traces to a frozen claim and source ID near the claim (beyond any bulk reference list);
- every recommendation maps to a passed `decision-audit.md` row, and option statuses match it;
- the report adds no unrequested routes or recommendations;
- references are standalone and usable outside the run directory;
- gaps that affect the decision are disclosed where they matter;
- the process ledger states the real report mode, worker counts, receipts, and anomalies.

Set `state` to `reviewed` in `state.json`, then run `scripts/check.py <run> --promote` (you MUST NOT write `done` directly into `state.json`, because only `check.py --promote` certifies a run after verifying all stage artifacts).
