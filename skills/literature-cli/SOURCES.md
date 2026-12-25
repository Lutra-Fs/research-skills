# Literature sources

Provenance only; nothing here is a rule.

- 2026-10-07: `literature-acquisition` became `literature-cli` (search, fetch, state); the judgement workflow is the manual `literature-review` skill, so only one short description is always on; the CLI, tests and schema moved here unchanged apart from the Phase 1 visibility fixes (paging totals, `files --selected`, acquire summary).
- 2026-12-25: the hard-coded single-institution adapter in `institutional.py` became a vendor-generic core plus a small Python plugin protocol (`InstitutionalAdapter`: `is_landing_url`, `is_provider_service_url`, `is_reader_url`, `entry_urls`, loaded from `LITERATURE_INSTITUTION_PLUGIN`, else `~/.config/literature-cli/adapter.py`, never from the project or working directory). A brief intermediate JSON-profile design was replaced the same day because gateways differ in behaviour, not just hostnames, and its schema validation had grown to ~600 lines of core. The institution-specific protocol notes were folded into `references/institutional-access.md` as vendor-generic recipes (Alma, OpenAthens, Ebook Central), the owner's own adapter moved to a private skill, and the public tests run against the anonymous `tests/fixtures/example_adapter.py`.
- Assignment lifecycle (fit, calibration, drafting, compliance, adversarial review) lives in `academic-writing`.
- Defaults (source caps, shortfall order, role prefixes) come from six behaviour runs and four design reviews; the reading-depth thresholds come from the owner's earlier Direct 3-5 / Hybrid 6-9 / NLM 10+ decision.
- Prose pass: `sepia`. NotebookLM operations: `nlm-skill`.
