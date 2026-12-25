# SOURCES.md — open-swarm

Provenance for the open-swarm skill. Lists only verified public sources and local observations. States what was explicitly excluded and the clean-source boundary. Every *Adopted* bullet below describes the version that first adopted the pattern, not the current runtime text; the Changelog records later replacements.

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
  - **Integration via the host harness** — the harness loads the skill and delegates. → our preference for the host harness's native delegation primitive.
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
- Not adopted: the run's domain content, its file layout, or any internal tooling.

### 6. Prior `open-swarm` skill files (refactor baseline)

- Path: this repository's earlier `open-swarm` files (`SKILL.md`, `SPEC.md`, `SOURCES.md` at prior versions)
- Status: this workspace's own files, read as the in-place refactor baseline.

### 7. Real Kimi swarm artifacts — local download (verified, locator local)

- Provenance label: local download of the observed run (source #5; locator withheld — 36 files: `plan.md` → 10 dimension research files → `cross_verification.md` + `insight.md` → `sec00–09.md` → `agent.final.md` → `fixed.md` → `.docx`).
- Status: the user's own downloaded output of the observed run (source #5); read locally 2026-08-11.
- Adopted (Stage 1): the per-evidence block format (Claim / Source / URL / Date / Excerpt / Context / Confidence); the **tiered cross-verification document** (High ≥2 partitions / Medium / Conflict zone / Low); the **derived-insight document** (`Derived from [Pn+Pm] / Rationale / Implications / Confidence`); the `plan` artifact before decomposition.
- Adopted (Stage 2): the `outline` → dependency-ordered chapter writing → review → fix → assemble pipeline; the write-worker pattern (one chapter file each + a shared append-only references file).
- **Not adopted (local-agent pragmatism):** Kimi's aggressive 4 fixed rounds (we group conservatively by dependency level); the delegated fix-worker (the coordinator fixes inline); the in-skill `.docx` rendering (handed to `kami`).
- A saved Gemini Deep Research visible trace showed iterative searches and evolving research summaries, but did not expose enough implementation detail to infer a specific breadth/depth algorithm. It is behavioural evidence only.

### 8. Multi-platform benchmark and v0.4 execution regression (local, private)

- Provenance label: a task-local private corpus captured from user-visible outputs for Kimi Agent Swarm, Gemini standard, Grok standard, ChatGPT Deep Research, Gemini Deep Research, and GPT-5.6 Sol Pro, plus the local open-swarm output and run log.
- Locator policy: the corpus remains outside the reusable skill and contains personal task content. The skill stores only generic behavioural conclusions.
- Observed:
  - the best decision outputs separated a general rule from candidate eligibility, controllability, deadlines, and fallback triggers;
  - high source or agent counts did not predict correctness—one broad deep-research run retrieved relevant source material yet still synthesized a recommendation that contradicted it;
  - Kimi's visible run produced a strong artifact chain, while its scale and report length did not eliminate overconfident claims;
  - the local v0.4 run log recorded five initial research workers followed directly by coordinator-written verification and report artifacts; no gate reviewer, refill, outline, chapter workers, or final reviewer actually ran;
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

## Clean-source statement

A proprietary `deep-research-swarm` skill present in another environment was **not** accessed, read, or copied from; none of its source code, hidden instructions, private traces, tests, or generated artifacts were inspected. This skill is therefore a **clean-source reimplementation**: based on (a) the public sources above, (b) user-visible product behavior and user-owned outputs, and (c) this project's own earlier files. Observable outputs are requirements and evaluation evidence, not implementation evidence — they justify outcome-level gates, not copying wording, schemas, prompts, algorithms, thresholds, or code. This was not a formal two-team clean-room procedure, so the claim is clean-source reimplementation, not proof of isolation or feature parity.

## Changelog

- 2026-08-11 — v0.2.0–v0.5.1: research-only refactor of the earlier skill into this `SOURCES.md`; NVIDIA, khazix and Reddit sources verified (private chat URL replaced by a non-resolving label; NVIDIA tool-specific capability stripped); scope widened to research + report writing with the `[P{n}-S{m}]` citation namespace and inline coordinator fixes; benchmark-driven reliability rewrite (manifest/state machine and validator, applicability evidence, high-stakes decision audit, bounded refill, adaptive concurrency, conditional report fan-out, independent final review); v0.5.1 made replay the default for skill regression with one global query budget. No external source was added after v0.3.2.
- 2026-08-19 — v0.6.0–v0.7.0: generalized execution feedback without retaining domain conclusions — typed decision inputs, option carry-cost/status lifecycle, artifact-first one-shot children, fresh-reviewer recheck after `FIX`, exact request and pre-review snapshots, runtime-anomaly disclosure, query-receipt reconciliation; removed the overdesigned `task_mode` in favour of the user's explicit deliverable shape; adopted critical-path, straggler, immutable-collection and skill/runtime-boundary lessons from two public commentaries (no vendor scale or benchmark numbers); made the protocol harness-agnostic (required capability gate, adapter-neutral terms, two-unit fan-out minimum). No new external source was used beyond those two commentaries.
- 2026-09-26 — v0.7.2: precision pass against skill-authoring rules (heading/version, quota and report-mode deduplication, one dead validator branch removed). No behavioral contract or command surface changed.
- 2026-10-02 — local audit repair: initial and refill source definitions both participate in citation validation; map/final keys without evidence definitions fail. Maintenance-only records are [working set](evidence/working-set.md), [holdout set](evidence/holdout-set.md), and [findings log](evidence/findings-log.md); they are not runtime research inputs.
- 2026-10-06 — v0.8.0–v0.9.0: moved `SPEC.md`, `SOURCES.md` and the evidence fixtures into `maintenance/`; added the executor-mapping table to `references/harness-contract.md`; reworked around the six-stage `state.json` machine and `scripts/check.py` (replacing the schema-v3 manifest and the 836-line validator); merged citation map, verification and insights into `evidence-pack.md`; split `multi_writer` into `references/multi-writer.md` (informed by a private run trace, behavior only); moved the decision-support audit to `evidence-review`; reviews defer to `evidence-review` for juries. Replayed the 2026-08-18 run through the new checker.
- 2026-10-06 — v0.9.1–v0.9.2: re-read the public Kimi Agent Swarm help page and adopted the partition shapes (question, item shard, perspective) and the critical-path cost test (no vendor scale numbers); redrew the `evidence-review` boundary (open-swarm produces and gates; evidence-review judges), made candidate-specific fields optional, and slimmed `evidence-review` staged-synthesis to selection and exposure control.
- 2026-12-25 — cleanup aligned with the `evidence-review` refactor: perspective fan-out points to `evidence-review` `references/staged-synthesis.md` (which now suggests `/open-swarm` rather than invoking it); `check.py` fixed so registry keys match on exact boundaries (`P1-S1` is no longer satisfied by `P1-S10`) and a non-list `runtime_anomalies` fails as promised; runtime references slimmed by deduplicating card, review-checklist and harness tables; the quota-safe iteration ladder moved from `references/evidence-budget.md` to `SPEC.md`; harness names, hardcoded paths, private artifacts and domain nouns removed from maintenance files. No new external source was used.
