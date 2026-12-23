# Evidence appraisal and reading record

Weight each source against the specific claim it carries. Reading depth and source budgets live in [`SKILL.md`](../SKILL.md).

## Evidence weight

| Weight | Typical sources | Permitted evidentiary role |
|---|---|---|
| **High** | Well-conducted systematic review / meta-analysis, robust empirical study, authoritative official dataset | Central findings, bounded conclusions, prevalence or effect claims |
| **Medium** | Peer-reviewed qualitative or design study, reputable policy report, full conference paper | Mechanisms, lived experience, implementation context, qualified comparisons |
| **Low / cautious** | Preprint, small pilot, weakly described study | Emerging or tentative points, explicitly qualified |
| **Context only** | News, blog, institutional or commercial page | Background framing only (you MUST NOT rely on context-only sources for the main evidentiary burden) |

Appraise methodology alongside source type: a narrow or outdated systematic review can carry lower weight than a well-matched empirical study, and a qualitative study can be primary evidence for lived experience.

Source-type adjustments: consulting-firm reports (e.g. McKinsey) are attributed as industry estimates rather than empirical findings; in fast-moving fields such as computer science, preprints stay when explicitly marked as preprints or design proposals, while peer-reviewed studies carry the central claims; a commercial "best X" listicle is replaced with a scholarly or official source.

## Fitness under brief constraints

Lock brief constraints first (`requirements.md` in `academic-writing`: date window, source types, local context, prescribed readings). High citation count overrides none of those constraints, and a small set of strong core sources can legitimately be reused from different angles across sections. Check:

- sample size and selection logic (for reviews: database coverage and search transparency)
- author/institution concentration and self-citation
- effect sizes and uncertainty relative to claim strength
- venue, peer-review status, and disciplinary fit
- whether the source is prescribed or optional

Record the exclusion or demotion reason whenever a topically relevant source fails fitness. Reject any draft synthesis that treats titles/snippets as findings, rests a central contested claim on an abstract-only record, presents policy/commercial pages as causal proof, generalizes a local study without warrant, or drops conflicting evidence.

## Anchor reading record

Maintain one structured record per `anchor` source (required for the 3–5 anchors even when using NotebookLM):

| Field | Content |
|---|---|
| Research question | What the study investigated |
| Method / design | What the design can establish |
| Population / context | Sample, setting, jurisdiction |
| Main finding | Direction, magnitude, uncertainty |
| Limitation | Threats to validity or transferability |
| Evidence weight | `high` / `medium` / `low` / `context` + rationale |
| Safe claim | Strongest defensible wording |
| Unsafe claim | Common overreach to avoid |
| Review role | `anchor` / `support` / `counter` / `context` |

## Output shapes

- **Evidence table:** One row per selected source — citation, design/sample, context, main finding with uncertainty, weight, role, safe claim, full-text status, and peer-review verification method (journal statement or PDF front matter).
- **Shortlist / DOI lookup:** Title, authors, year, venue, DOI or stable URL, access status, relevance note, and ranking basis (metadata, abstract, or full text).
- **Annotated bibliography:** Question, method, findings, limitations, relevance; prefer full text and mark `abstract-only` entries.
- **Review plan:** Scope, strands, terms, providers, eligibility criteria, structure, and access risks; report only searches actually executed.
- **Local context:** Keep Australian sources (Trove, government/professional bodies) distinct from peer-reviewed scholarship.

## Project notes

Keep machine state in `<PROJECT>/literature.sqlite` and PDFs in `<PROJECT>/papers/`; query `history`, `show`, and `files` instead of duplicating state in prose logs. For multi-round work, an optional `<PROJECT>/progress.md` records human decisions only (scope, constraints, anchors/weights/roles, exclusions, route changes, user corrections, resume point). You MUST NOT store keys, cookies, or signed URLs in project notes (credential-leak risk), and MUST NOT write PDFs or project notes into `<SKILL_ROOT>` (the skill directory is shared and version-controlled).
