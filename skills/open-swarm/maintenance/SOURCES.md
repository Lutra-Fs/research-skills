# SOURCES.md — open-swarm

Provenance for the open-swarm skill. Lists only verified public sources and local observations. States what was explicitly excluded and the clean-source boundary.

## Public sources

### 1. Kimi Agent Swarm — public help page (verified)

- URL: https://www.kimi.com/zh-cn/help/agent/agent-swarm (also reachable via `zh-sg`)
- Accessed: 2026-08-11
- Status: public documentation page; content read and summarized.
- Adopted:
  - Architecture framing: a coordinator ("coach/commander") directs specialist sub-agents ("players"); the structure is designed by the system, not hand-wired.
  - **Context sharding** — each sub-agent keeps its own context and reports only salient conclusions. → our evidence-packet return + "no private reasoning traces."
  - **Safeguards against serial collapse and meaningless "fake" parallelism.** → our gate's independence/overlap checks.
- Not adopted: any product-specific scale (≤300 workers, 4000 tool calls, 4.5× speedup), training method, or platform implementation detail. Not targets for this personal skill.

### 2. NVIDIA — "Add a specialized deep-research skill to agent harnesses" (verified)

- URL: https://developer.nvidia.com/blog/add-a-specialized-deep-research-skill-to-agent-harnesses/
- Accessed: 2026-08-11
- Status: public NVIDIA technical blog; content read.
- Adopted (**general design principles only — no NVIDIA tool-specific capability is used**):
  - **Thin-router pattern** — a deep-research skill is a `SKILL.md` that routes intents and delegates, rather than rebuilding "retrieval, planning, synthesis, and citation logic inside each harness." → our "skill defines the contract; the host harness's native sub-agent primitive provides the mechanism."
  - **Intent classification before work** — an intent classifier decides depth; a clarifier resolves ambiguity before retrieval. → our gate (single-vs-fan-out before any work) + the optional ≤2 clarifying questions.
  - **Integration via the host harness** — the harness loads the skill and delegates. → our "prefer native delegation (delegate_task / Task / …)."
- **Not adopted (NVIDIA tool-specific, explicitly excluded):** the "AI-Q" server product, its enterprise data-sovereignty pipeline, its retrieval implementation, and its token/TTL handling. Our run limits and partial-results exit are justified independently (a personal run should be bounded), **not** derived from NVIDIA's product. NVIDIA defines no per-claim citation schema — the `[Sn]` source-key + per-claim finding schema in `SKILL.md` is our own design.

### 3. khazix-skills — hv-analysis SKILL.md (verified)

- URL: https://github.com/KKKKhazix/khazix-skills/blob/main/hv-analysis/SKILL.md
- Accessed: 2026-08-11
- Status: public GitHub skill file; content read.
- Adopted (general patterns):
  - **Goals-not-means prompting** — sub-agent prompts describe the goal ("获取/调研/了解"), not the mechanical means ("搜索/爬取"). → how the coordinator writes PARTITION missions.
  - **Gap-honesty** — "如果某个信息搜不到，诚实标注「该信息暂缺」，绝不编造." → a hard worker rule + the packet `gaps` field.
  - **Circular-reporting check** — guard against sources merely citing each other ("循环印证假象"). → added to conflict verification.
- Not adopted: the HV (horizontal/vertical) decomposition template and the PDF/word-count specifics are content choices for that skill's report genre, not part of our general research-swarm contract.

### 4. Reddit r/hermesagent — "deep_research_skills" thread (verified)

- URL: https://www.reddit.com/r/hermesagent/comments/1vijk6c/deep_research_skills/
- Accessed: 2026-08-11 via kimi-webbridge (real browser; a headless fetch had been 403-blocked).
- Status: public thread; post + 11 comments read.
- Adopted (community-reported patterns; corroborating, not authoritative):
  - **Native delegation + per-agent permission rules** (u/No-Wall6427's "fleet"): a four-role pipeline where delegation uses the harness's built-in task tool, gated by per-agent tool allowlists / credit caps / allowed-children / a single finalizer — and the *walls* are enforced in code (`contracts.js`), while the workflow lives in prompts. → validates "prefer native delegation" and sharpens our read-only boundary: where the harness supports per-agent tool allowlists or permission rules, enforce the boundary THERE, not only in prompts.
  - **Provenance + confidence markers + contradiction tracking** (u/Jonathan_Rivera, LLM Wiki skill): extraction → source capture → linked pages with provenance/confidence/contradiction tracking → cited synthesis. → corroborates our evidence packet + conflict verification.
  - **Gap-analysis then refill with a stop condition** (u/Otherwise-Layer8071, u/GTHell): after the first pass, run a gap analysis and one more wave to fill gaps, looping "until goal satisfied and stop condition arises." → our bounded gap-refill.
  - **Model vs workflow** (top-thread debate): both matter; a strong workflow makes a capable model better but cannot fully compensate for a weak model. → our "orchestration quality is bounded by the underlying model" limitation.
- Not adopted: specific products mentioned (Firecrawl, Vane/Perplexica, Local Deep Research, Co-STORM, opencode/Pi runtimes, SIFT/PUMA) are tool choices, not part of our harness-agnostic contract.

### Supplementary public commentary — "Multi-Agent 的新趋势：从 Agent Team 到 Agent Swarm"

- Author / URL: 周星星, https://zhuanlan.zhihu.com/p/2069524382196691517
- Accessed: 2026-08-19 from a user-provided text snapshot.
- Status: secondary commentary with links to primary materials; its product dates, benchmark numbers, and architectural claims were not independently reverified for this revision.
- Adopted as design critique, not factual authority:
  - separate lossless collection from semantic synthesis so a coordinator summary does not become the only surviving copy of worker output;
  - assess critical-path imbalance and stragglers rather than treating worker count or aggregate activity as progress;
  - keep generation and independent acceptance distinct, and judge evidence rather than worker votes;
  - describe a skill honestly as a protocol over the host runtime, not as a replacement for runtime state, messaging, locking, or recovery.
- Already covered before this source: artifact-first evidence files, leader-only integration, no vote-based truth, independent review, bounded refill, terminal-state accounting, and deterministic structural validation.
- Not adopted: thousand-agent scale, worker mesh, recursive planners, per-worker verifier loops, vendor-specific hooks, model-routing economics, quoted benchmark gains, or claims that agent quantity reliably produces creative discovery.

### Supplementary public notes — "multiagent collaboration 问题的初步整理"

- Author / URL: chengyongru, https://chengyongru.github.io/blog/notebook/multiagent/
- Accessed: 2026-08-19 with the local privacy-first reader.
- Status: public secondary notes linking to 2026 papers; the linked papers' benchmark results and numerical claims were not independently reverified for this revision.
- Adopted as architecture critique:
  - require fan-out to exploit something beyond extra same-model deliberation, such as parallel environment actions, isolated/private context, distinct capabilities/data/permissions, or state beyond one session's practical capacity;
  - distinguish a portable semantic protocol from harness-specific task IDs, mailboxes, locks, cancellation, capacity discovery, and artifact transport;
  - treat natural-language coordination as insufficient evidence of executable runtime guarantees;
  - avoid shared mutable state in the portable core; if an adapter introduces it, the runtime owns versioning, idempotency, locking/leases, commit rules, and termination detection.
- Not adopted: the page's taxonomy as a new runtime mode system, its paper-level performance numbers, unrestricted natural-language collaboration, or an inference that more communication necessarily improves task success.

## Local observations

### 5. Observed chat run (user-owned, locator withheld)

- Provenance label: a user-owned Kimi chat observed 2026-08-11 via the user's browser session.
- **Locator policy:** the exact conversation URL is a private, user-owned locator and is **not** stored in this public skill file (kept only in task-local private records). This aligns with `SPEC.md` ("no private conversation locators in the skill").
- Status: behaviour observed, not source code.
- Adopted:
  - **Reusable workflow:** `scan → independent research shards → evidence files → conflict verification → synthesis/handoff`.
  - **The bypass lesson (load-bearing):** the coordinator downgraded a *recommended* parallel step to single-agent, justifying with "I have full context, the sub-agents are only recommended." → our **artifact-producing gate**.
  - **Conflict resolution done right:** the coordinator read the underlying evidence, found one worker had misread the brief, and resolved by inspection — *without* a verifier. → our **read-and-resolve → verifier-or-disclose** rule.
  - **Dependency-ordered fan-out** in the downstream writing stage. → informs the parallel-writing archetype documented (out-of-scope) in `SPEC.md`.
  - **Capacity guessing** (limits inferred from rule text). → our "read concurrency slots at runtime."
- Not adopted: the run's domain content, its `/mnt/agents/...` file layout, or any internal tooling.

### 6. Prior `open-swarm` skill files (refactor baseline)

- Path: `~/.agents/skills/open-swarm/{SKILL.md, SPEC.md, SOURCES.md}` (prior versions)
- Status: this workspace's own files, read as the in-place refactor baseline.

### 7. Real Kimi swarm artifacts — local download (verified, locator local)

- Provenance label: local download of the observed run (source #5; locator withheld — 36 files: `plan.md` → 10 dimension research files → `cross_verification.md` + `insight.md` → `sec00–09.md` → `agent.final.md` → `fixed.md` → `.docx`).
- Status: the user's own downloaded output of the observed run (source #5); read locally 2026-08-11.
- Adopted (Stage 1): the per-evidence block format (Claim / Source / URL / Date / Excerpt / Context / Confidence); the **tiered cross-verification document** (High ≥2 partitions / Medium / Conflict zone / Low); the **derived-insight document** (`Derived from [Pn+Pm] / Rationale / Implications / Confidence`); the `plan` artifact before decomposition.
- Adopted (Stage 2): the `outline` → dependency-ordered chapter writing → review → fix → assemble pipeline; the write-worker pattern (one chapter file each + a shared append-only references file).
- **Not adopted (local-agent pragmatism):** Kimi's aggressive 4 fixed rounds (we group conservatively by dependency level); the delegated fix-worker (the coordinator fixes inline); the in-skill `.docx` rendering (handed to `kami`).
- A saved Gemini Deep Research visible trace showed iterative searches and evolving research summaries, but did not expose enough implementation detail to infer a specific breadth/depth algorithm. It is behavioural evidence only.

### 8. Multi-platform benchmark and v0.4 execution regression (local, private)

- Provenance label: a task-local private corpus captured from user-visible outputs for Kimi Agent Swarm, Gemini standard, Grok standard, ChatGPT Deep Research, Gemini Deep Research, and GPT-5.6 Sol Pro, plus the local open-swarm output and zcode root log.
- Locator policy: the corpus remains outside the reusable skill and contains personal task content. The skill stores only generic behavioural conclusions.
- Observed:
  - the best decision outputs separated a general rule from candidate eligibility, controllability, deadlines, and fallback triggers;
  - high source or agent counts did not predict correctness—one broad deep-research run retrieved relevant public-school material but still synthesized an invalid sponsorship escape;
  - Kimi's visible run produced a strong artifact chain, while its scale and report length did not eliminate overconfident claims;
  - the local v0.4 root log recorded five initial research workers followed directly by coordinator-written verification and report artifacts; no gate reviewer, refill, outline, chapter workers, or final reviewer actually ran;
  - the local shared search provider produced substantial rate limiting under wide simultaneous fan-out;
  - a Red Team section that exposes a contradiction but does not repair the main recommendation is decorative, not a validation gate.
- Adopted in v0.5:
  - candidate-applicability and decision-audit fields;
  - source-based rather than partition-vote confidence;
  - contradiction-driven bounded refill;
  - conditional single-writer versus multi-writer routing;
  - small initial search concurrency;
  - run manifest, worker handles, explicit state machine, and deterministic artifact validation.

### 9. v0.5.1 fresh milestone run and follow-up feedback (local, private)

- Provenance label: a fresh isolated run on a previously used complex decision benchmark, followed by user review of the recommendation and visible task/child traces.
- Locator policy: personal task content and exact task locators remain outside the reusable skill. Only generic execution findings are retained.
- Observed positive behavior:
  - the gate, two bounded research waves, one decision-targeted refill, evidence freeze, single-writer synthesis, independent review, repair, recheck, and deterministic validation all actually ran;
  - worker artifacts and host handles were sufficient to reconstruct the run even when a wait call was interrupted;
  - the run stopped below the approved query cap when remaining gaps required private documents or future external state rather than more public search.
- Observed failure/limitation:
  - the final recommendation treated preservation of a second route as inherently valuable without adequately charging its attention, deadline, and execution costs;
  - the first reviewer was continued with a follow-up message for focused recheck, creating avoidable dependence on child-conversation continuity;
  - the input artifact summarized rather than preserved the exact user request, and the pre-review draft was not retained as a standalone artifact;
  - a host-level interrupted turn and cancelled wait were visible in the task trace but absent from the final manifest.
- Adopted in v0.6:
  - user constraints and preferences are separated from externally verifiable claims;
  - options receive `active`, `hedge`, `monitor`, `deferred`, or `rejected` status after carry-cost and exercise-window analysis;
  - pathway state transitions are audited explicitly;
  - children use artifact-first one-shot contracts; repair/recheck uses a fresh child rather than conversational continuation;
  - schema-v3 runs preserve the exact request and pre-review draft, reconcile query receipts, and disclose observed runtime anomalies.
- Not adopted: any domain-specific conclusion, route ranking, career, policy, jurisdiction, or benchmark answer.

## Explicit exclusions

NOT accessed, NOT read, NOT used:

- **`/app/.agents/skills/deep-research-swarm/`** — excluded. Not opened, not read, not copied from. If it exists in another environment, it was not consulted.

## Clean-source statement

This is a **clean-source reimplementation with respect to hidden or proprietary implementation material**: no original source code, hidden skill instructions, private reasoning trace, tests, or generated implementation artifacts from `/app/.agents/skills/deep-research-swarm/` were inspected or used.

- Basis: (a) the public sources above, (b) user-visible product behavior and user-owned outputs, and (c) this project's own earlier local skill files.
- Boundary: observable outputs are requirements and evaluation evidence, not implementation evidence. They may justify outcome-level gates, but not copying wording, schemas, prompts, algorithms, thresholds, or code from an unseen system.
- Legal/process precision: this was not a formal two-team clean-room procedure with an independently authored specification and isolated implementation team. The accurate claim is therefore **clean-source reimplementation**, not proof of formal clean-room isolation or feature parity.

## Changelog

- 2026-10-02 — local audit repair: initial and refill source definitions both participate in citation validation; map/final keys without evidence definitions fail. Maintenance-only records are [working set](evidence/working-set.md), [holdout set](evidence/holdout-set.md), and [findings log](evidence/findings-log.md); they are not runtime research inputs.

- 2026-08-11 — initial `SOURCES.md` (v0.2.0, research-only refactor).
- 2026-08-11 — v0.3.0: NVIDIA verified and promoted to a cited source; private chat URL replaced with a non-resolving provenance label.
- 2026-08-11 — v0.3.1: stripped NVIDIA tool-specific capability (token/TTL); added khazix hv-analysis source.
- 2026-08-11 — v0.3.2: Reddit thread accessed via webbridge and promoted to a verified source; folded in fleet/delegation, gap-refill, and model-vs-workflow patterns.
- 2026-08-11 — v0.4.0: scope expanded to research + report writing (Stage 2 folded in per user decision). Real Kimi artifacts (#7) now inform both stages. Codex P2s fixed (refill→freeze→verify order; `[P{n}-S{m}]` citation namespace; coordinator scopes-but-doesn't-grant authority; context minimization; free-slot capacity). Dropped in-skill `.docx` (render via `kami`); fix applied inline by coordinator; waves conservative.
- 2026-08-11 — v0.5.0: benchmark-driven reliability rewrite. Replaced prose-only completion with an explicit manifest/state machine and validator; added source/applicability evidence, high-stakes decision audit, contradiction-driven refill, adaptive provider concurrency, conditional report fan-out, independent final review, and truthful process ledger. Removed the unsupported inference that a visible Gemini trace revealed a fixed depth/breadth implementation.
- 2026-08-11 — v0.5.1: quota-safe iteration. Added offline replay as the default for skill regression, targeted refresh and explicit fresh modes, one global query budget that refill cannot renew, worker tool restrictions where supported, and validator checks for declared mode/authorization/usage. No new external source was used for this change; it responds to the observed local 429/quota cost and the user's explicit budget constraint.
- 2026-08-19 — v0.6.0: generalized the latest execution feedback without retaining domain conclusions. Added user-decision-policy types, option carry-cost/status lifecycle, state-transition auditing, artifact-first one-shot children, fresh-reviewer recheck after `FIX`, exact input and pre-review snapshots, runtime-anomaly disclosure, query-receipt reconciliation, schema-v3 validation, and anonymized cross-domain maintenance holdouts. No new external source was used.
- 2026-08-19 — v0.6.1: corrected a benchmark-induced overgeneralization. Deep research now routes explicitly to `evidence_synthesis` or `decision_support`; option lifecycle and decision audit apply only to the latter, never require two routes, and evidence-only runs are forbidden from manufacturing recommendations. No new external source was used.
- 2026-08-19 — v0.6.2: removed the overdesigned `task_mode` introduced in v0.6.1. The plan now preserves the user's explicit deliverable shape and counts directly: requested alternatives are analyzed, unrequested routes are not invented, and option lifecycle remains only a conditional audit tool for consequential recommendations. No new external source was used.
- 2026-08-19 — v0.6.3: incorporated only the non-duplicative lessons from a user-provided public commentary snapshot: name the likely critical path, bound non-load-bearing stragglers, keep immutable collection ahead of semantic synthesis, and state the skill/runtime boundary explicitly. No vendor scale or benchmark claim was adopted without primary verification.
- 2026-08-19 — v0.7.0: made the core protocol explicitly harness-agnostic. Added a required capability gate and adapter-neutral definitions for executors, execution receipts, artifact locators, and completion evidence; relegated capacity, cancellation, tool restrictions, filesystem transport, and distributed-state mechanisms to optional adapters. Fan-out must now name a non-substitutable advantage over one-agent execution, and the fixed three-partition completion rule was reduced to the semantic minimum of two independent units. No linked benchmark number was adopted without primary verification.
- 2026-09-26 — v0.7.2: precision pass against skill-writer/skill-creator authoring rules. Removed the version suffix from the SKILL.md heading (frontmatter owns it), deduplicated quota/allowlist and report-mode wording that `references/evidence-budget.md`, `references/harness-contract.md`, and `references/report-stage.md` already own, removed an unreachable retrieval-health branch plus its orphaned constant from `scripts/validate_run.py`, and set the script's exec bit. No behavioral contract, invariant, or command surface changed.
- 2026-10-06 — v0.9.0: reworked around a six-stage file-based state machine (`planned → collected → frozen → drafted → reviewed → done`) with `state.json` and a ~200-line `scripts/check.py` replacing the schema-v3 manifest and the 836-line validator. Merged citation map, verification and insights into `evidence-pack.md`; folded gate/diagnosed/synthesized states into their neighbours; split `multi_writer` into `references/multi-writer.md` (informed by a private multi-agent run trace, behavior only, nothing copied); moved the decision-support audit to `evidence-review/references/decision-support-audit.md`; reviews now defer to `evidence-review` for juries and heavy audits. Replayed the 2026-08-18 run through the new checker.
- 2026-10-06 — v0.8.0: moved `SPEC.md`, `SOURCES.md` and the evidence fixtures into `maintenance/`; added an executor-mapping table to `references/harness-contract.md`.
- 2026-10-06 — v0.9.1: re-read the public Kimi Agent Swarm help page (English and Chinese versions). Adopted the partition-shape idea (question, item shard, perspective) so repeated-item tasks are no longer rejected by the gate, and the critical-path framing (slowest unit per stage, summed) as the gate's cost test. Vendor performance numbers and scale limits were not adopted.
- 2026-10-06 — v0.9.2: boundary with evidence-review redrawn (open-swarm produces and gates; evidence-review judges). Candidate-specific fields made optional; review and admission methods referenced, with inline fallback; evidence-review staged-synthesis slimmed to selection and exposure control.
