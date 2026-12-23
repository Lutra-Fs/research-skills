# Evidence Review maintenance contract

Support existing-artifact audits and independent staged evidence synthesis.
The jury is a shared evaluation component, not a third mandatory pipeline.
Keep shared evidence/adjudication rules in `SKILL.md`; pack freezing, revision rounds, and panel modes in `references/review-jury.md`; role admission, quote guards, and recovery in `references/artifact-audit.md`; host-agnostic transport in `references/dispatch.md`.
Domain references preserve generalisable methodological checks, never single-assignment quotas, harness-specific commands, or local machine paths.

Dispatch uses the host's built-in subagent/thread tool or a configured cross-family dispatcher at runtime.
Isolated reviewer directories default to the system temporary directory outside the main project tree. Separate `cwd` alone does not certify isolation from injected context or tools; retain admitted reports and reproducibility records in the main project before cleaning temporary workspaces.

Preserve Hermes attribution and links in `SKILL.md` frontmatter. Do not create a second canonical copy when changing host registration.

Regression checks:
- Audit a supplied report: return supported findings, not an unrequested winner/backup.
- Review one finished draft with two models: use `single-panel-review.md` + `review-jury.md` + `dispatch.md`.
- Synthesize literature lanes without selection: return synthesis, directness limits, and uncertainty (`staged-synthesis.md` + `literature-evidence-integration.md`).
- Verify named fixes vs blind recheck: targeted checks expose earlier findings without prior numeric marks; fresh blind reviews exclude both (`review-jury.md`).
- Dispatch independent reviewers: launch the budgeted batch before waiting; disclose dependency gaps if no independent dispatch tool exists rather than reviewing inline as if independent.
