# Draft and Evidence Verification Pipeline

Governs drafting between `plan` and `check`, plus evidence preservation across any optional prose pass. `references/plan.md` owns the claim-to-evidence map; `references/style.md` owns the academic register and genre profile.

## The pipeline

Precondition: re-verify calibration-pack facts against originals (`references/plan.md`, Calibration-pack integrity).

1. Draft from the calibrated `argument-map.md` (by argument function, applying `references/style.md`). Keep the introduction provisional while drafting the body, and finalise or re-sync the introduction and its **`argument roadmap`** once the body sections stabilise so every previewed part, theory, and **`brief term`** matches the finished argument.
2. Verify central, numerical, quoted, methodological, and disputed claims against originals before any prose pass: you MUST NOT pass unverified claims into an external prose skill, because prose edits can obscure factual errors before they are checked.
3. **Optional prose/cadence pass:** When permitted by the brief's AI policy and useful for tightening or cadence checks, delegate to the installed prose skill (`sepia` or a local academic prose skill), supplying `references/style.md` by absolute path as the academic venue profile. Skip for search strings, metadata tables, evidence matrices, logs, source lists, or clean drafts that need no pass.
4. **Veto pass & post-edit check:** Reconcile proposed or applied prose edits against `argument-map.md` under the Preservation invariants below; revert any edit that alters claim strength, qualifiers, numbers, quotations, **`brief terms`**, or citation placement. Once prose and citation verification pass, proceed to any closing interview (`defer`) and then `check` for rendering and compliance.

## Preservation invariants

You MUST preserve all of the following across every edit or prose pass so expression changes cannot corrupt verified work:

- technical and disciplinary meaning, plus locked **`brief terms`**
- uncertainty and evidence qualifiers
- citation placement and source attribution
- quotations, numbers, and abstract-only markers
- the author's intended stance and required academic register

Rebuild a structural defect within the requested scope and log the decision and cost with `wlog.py note`; return to the author when rebuilding would change the question, thesis, or requested scope.

## Safe compression under word limits

When a hard word limit requires cuts, delete redundant, speculative, or non-argumentative sentences or paragraphs as whole units before trimming local phrasing. Preserve topic sentences, unique evidence, analysis, counterargument, and necessary qualifications; reread for coherence and verify no citation becomes orphaned.

## AI-detection boundary

Treat prose passes as quality improvements only, never as AI-detector evasion: surface LLM rewrites do not remove structural predictability and can raise risk. Where the brief restricts AI-generated prose or institutional AI detection applies, the author rewrites flagged passages in their own words and grounds them in concrete case specifics, observed data, and personal judgment.

## Reverify when full text arrives

When a previously abstract-only source becomes available, recheck every dependent claim, method description, and limitation, and correct the body directly. Repeat the post-pass evidence check on materially revised passages.
