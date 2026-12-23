# Search strategy

Load for multi-query, bilingual, interdisciplinary, or domain-specific searches.

## Evidence strands

Break the question into 2–4 substantive strands before choosing providers (e.g. definition/theory, prevalence/effect, mechanism/lived experience, implementation/policy context, limitation/counterargument). Specify population, concept, outcome, setting, date window, and source type per strand. Derive search terms from the evidence gap rather than copying assignment titles verbatim.

## Query design

Run focused queries per facet — disciplinary terminology, theoretical construct, population/setting variant, counterevidence/barriers, and local-context variant. For interdisciplinary topics, query each discipline's own vocabulary:

```bash
lit search "AI teacher workload reduction" --source s2,oa,eric --limit 20 --project "<PROJECT>"
lit search "teacher administrative workload education policy" --source eric,trove --limit 20 --project "<PROJECT>"
```

## Bilingual search

When Chinese or other non-English scholarship matters, query both the target language and English using natural academic terminology in each language (avoid literal word-for-word translation). Load `opencli-usage` before running CNKI via `opencli` (resolved through `PATH` or the host's configured install path):

```bash
opencli cnki search "教师信念 学生动机" --limit 15 -f json
```

If OpenCLI is unavailable in the current environment, run the remaining providers and explicitly report the Chinese-database coverage gap. Without a DOI, compare translated title, romanized authors, year, venue, and study design before treating two records as the same study.

## Saturation stopping

Stop expanding when the selected corpus is saturated:

1. Every planned strand has fit-for-purpose sources.
2. Central claims rest on stronger evidence than background claims.
3. Counterevidence, null/conflicting findings, and key limitations are covered.
4. Required local context is present.
5. New queries converge on already-held classics or duplicates.

For assessed work, re-audit saturation against every rubric criterion, required issue, learner profile, and prescribed course text before closing search. Formal systematic or scoping protocols use their own predefined stopping rules.

Screening is non-destructive: `lit exclude` sets a selection status, and every candidate record stays in `literature.sqlite` until synthesis selects the key sources per claim, because a source passed over for one strand can carry another.

## Deduplication

`search --project DIR` merges identical DOIs and repeated provider IDs automatically within the same publication/excerpt `entity_key`. For manually imported, CNKI, or NLM records, run `lit similar --project "<PROJECT>"` and verify matches in order: DOI/stable ID → normalized title → translated/repository title variant → author + year + venue + study details.

`similar` output is advisory: you MUST NOT merge or delete records on title similarity alone, because distinct works or editions can share near-identical titles. Retain the record with verified full text and stable publisher metadata while preserving provenance.
