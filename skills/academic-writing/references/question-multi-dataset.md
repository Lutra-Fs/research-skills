# Academic Multi-Dataset Research-Question Selection

Open this reference when choosing one research question across multiple supplied datasets or corpora, especially when comparing quantitative and qualitative options without method bias.

## Workflow

Use [staged-synthesis.md](../../evidence-review/references/staged-synthesis.md) for discovery, synthesis and
optional independent evaluation. Separate quantitative and qualitative lanes
when their validity checks differ; size tasks by evidence coverage and budget.

Keep quantitative and qualitative scouts independent: avoid asking one quantitative agent to judge qualitative corpora, or asking a qualitative agent to "challenge" an already named quantitative winner, because those prompts encode preference before evidence synthesis.

## Dataset-scout contract

Each dataset or corpus scout must:

1. inspect the actual supplied files, dictionary, protocol, or transcript set;
2. enumerate defensible RQ families supported by the supplied material without seeing current favourites;
3. record unit of analysis, usable sample/corpus, missingness, coding ambiguity, and source limitations;
4. test whether each premise holds up under scrutiny (avoid running a p-value tournament);
5. freeze the candidate table;
6. only then inspect forum/classmate overlap or exemplar proximity;
7. return a dataset-local shortlist, reserving course-wide selection for adjudication.

Keep each dataset or corpus traceable even when several units share one worker.

## Quantitative synthesis checks

The quantitative synthesiser compares every frozen candidate from all survey-data scouts and verifies load-bearing claims independently. Check:

- official weights, replicate weights, and plausible values in the supplied extract;
- whether rows support individual, class, school, or population inference;
- sentinel missing codes and category labels;
- simple-model and sensitivity-model sample sizes separately;
- whether categorical constructs need dummy coding instead of a linear score;
- sparse groups and unstable interactions;
- whether two year levels are independent cross-sections or a true panel;
- bounded non-causal wording (`associated with`, `differs across groups`, `in the supplied sample`) unless a causal design exists;
- whether technical complexity advances an educational argument.

Judge originality and assessment-chain fit separately from effect size or p-value.

## Qualitative synthesis checks

The qualitative synthesiser compares every frozen candidate from all corpus scouts and verifies corpus structure directly. Check:

- interview profile, participant role, institution/school, wave, and conversation as distinct units;
- whether apparent paired waves represent the same participant, the same organisation, or only a shared base identifier;
- whether interview schedules are comparable across waves or profiles;
- whether the evidence captures the target group's own accounts or third parties speaking about them;
- keyword prevalence strictly as corpus navigation, confirmed by coded analysis;
- whether the corpus supports participant experience, expert conceptual framing, or both;
- whether purposeful sampling and a transparent coding/audit-trail design fit the final-report word limit;
- risks of generic theme summary, framework reproduction, or unsupported change-over-time language.

## Forum and exemplar overlap

Use semantic labels consistently:

| Label | Meaning | Decision effect |
|---|---|---|
| **Exact** | Same dataset/population, focal predictor or phenomenon, outcome, and comparison axis | Reject if the brief prohibits such overlap; otherwise assess contribution |
| **Near** | Same central narrative with one changed subject, year, group, or secondary construct | Material originality risk; require a defensible contribution |
| **Adjacent** | Shared dataset or outcome family with a different focal phenomenon | Usually viable |
| **No overlap** | No meaningful competition for the central question | No originality penalty |

Check predictor–outcome overlap independent of theoretical framing, and check both classmates' latest posts and earlier broad versions when the forum census preserves them.

## Assessment-chain gate

Before admitting a finalist, require:

1. a focused RQ structure matching the brief;
2. enough educational importance for a short proposal;
3. enough literature meeting the brief's source and recency requirements for a focused review;
4. an analysis that fits the supplied report scope and word limit without becoming a variable catalogue;
5. transparent data/corpus limitations;
6. a question the supplied materials can answer directly.

## Shared jury pack

Give each finalist a neutral ID and equal fields:

- strongest defensible RQ wording;
- dataset/corpus and unit of analysis;
- minimum analysis design;
- verified premise evidence;
- measurement or corpus limitations;
- forum/exemplar overlap label and evidence;
- literature runway;
- proposal → review → final-report fit;
- most fragile premise and reversal condition.

Strip scout rank, legacy scores, model identity, and prior `locked` labels. Every juror receives the identical frozen pack.

## Final adjudication

Use the disagreement table in [evidence-review](../../evidence-review/SKILL.md). Recompute facts and
expose value and method trade-offs. When asked to select a question, return:

- one principal RQ;
- a backup RQ when requested or useful;
- the strongest reason not to choose the principal RQ;
- the evidence that would reverse the decision.
