# Working set

## EX-W01: Costly alternative kept active

- Label: negative
- Kind: fix
- Origin: human-verified
- Source: redacted local milestone run and user feedback
- Status: working
- Expected behavior: separate immediate and long-term objective layers; defer an alternative that cannot be exercised before a milestone and whose maintenance interferes with the principal route.
- Observed behavior: the report recommended active maintenance mainly because the alternative might be useful later.
- Skill delta: option status and carry-cost audit.
- Anonymization: removed personal profile, domain, policy, dates, and route names.

## EX-W02: Reviewer continuation dependency

- Label: negative
- Kind: edge-case
- Origin: human-verified
- Source: redacted visible task trace
- Status: working
- Expected behavior: after a review returns `FIX`, apply corrections and launch a new one-shot recheck reviewer with a separate artifact and handle.
- Observed behavior: the same reviewer conversation received a follow-up recheck request.
- Skill delta: artifact-first one-shot recheck contract.
- Anonymization: removed task identifiers, model names, and report content.

## EX-W03: Bounded successful swarm

- Label: positive
- Kind: true-positive
- Origin: mixed
- Source: redacted local milestone run
- Status: working
- Expected behavior: independent gate, bounded partitions, diagnosis-driven refill, evidence freeze, single-writer routing when appropriate, review/repair, and unused budget left unused.
- Observed behavior: all stages occurred and the run stopped below its cap.
- Skill delta: preserve current bounded state machine and conditional writer fan-out.
- Anonymization: removed personal content and source locators.
