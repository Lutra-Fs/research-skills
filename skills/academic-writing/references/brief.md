# Brief: assignment fit

Run before literature search, NotebookLM research, or drafting whenever official assignment materials exist (scale down to supplied constraints for non-assignment reviews).

## Gather and lock authority

Search the course and project workspace for the brief, rubric, template, exemplar, citation guide, AI policy, submission rules, and past feedback before asking; mark genuinely absent inputs `not supplied`.

**Authority order** (canonical across all stages): current rubric → current brief, submission instructions, required template, policies and guides (one tier) → exemplar and past feedback (calibration only; never copy exemplar wording). AI-generated summaries and secondary digests rank below every official source: verify exact question wording, command verbs, and key brief nouns (**`brief terms`**, e.g., strategies, interventions, policies, capacity) directly against official source files. Report conflicts and mark them `unresolved` before proceeding.

## Build `requirements.md`

Create `requirements.md` from `assets/requirements-template.md`, classifying each row as hard compliance, rubric-scored quality, guidance/preference, calibration example, or `unresolved`:

- Lock **`brief terms`** verbatim, plus rubric band distinctions (Pass/Credit/Distinction/HD), required scope, exclusions, word-count convention, section balance, citation/source rules, mandatory template headings/tables, file naming/attachments, and AI-disclosure rules.
- For multi-part or artifact-plus-commentary tasks, label each part's subject (target learners/users vs. author) and job (what the artifact does, why it is justified, or what the author learned), and scope each deliverable strictly to the requested genre (e.g., an activity brief covers that activity alone unless a full lesson plan is requested).
- Record every literal rubric placement directive ("in the introduction", "in the opening paragraph", "in the conclusion") so it is satisfied plainly at that named location.

## AI-policy boundary

- When the policy prohibits AI-generated drafting or rewriting, you MUST NOT generate submission prose; restrict assistance to permitted planning, research, explanation, or feedback.
- Use the supplied disclosure wording or template. When disclosure is required without supplied wording, write a short truthful statement of what the AI did, log it with `wlog.py note`, and keep it distinct from institutional boilerplate.

## Gate

Pass when every brief, rubric, template, citation, submission, and AI-policy rule has a classified `requirements.md` row with its source and verification method, and absent inputs are explicitly marked `not supplied`. Fail if the planned work answers an adjacent topic, substitutes generic literature for a required context, spends words on material the rubric ignores, or depends on an `unresolved` hard requirement.
