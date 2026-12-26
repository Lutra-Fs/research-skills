# Providers and search troubleshooting

Select the smallest provider set that covers the target discipline. Query framing and saturation stopping belong to `literature-review`.

## Source routing

| Discipline / need | Starting `--source` | Add when needed |
|---|---|---|
| Multidisciplinary | `oa,s2,cr` | domain provider for precision |
| Education | `eric,oa,s2` | `trove` (Australian context); `cr` (DOI repair) |
| Computing / AI | `s2,oa` | `cr` (metadata) |
| Biomedical / health | `pm,oa,cr` | `s2` (interdisciplinary) |
| Australian policy, theses, history | scholarly set + `trove` | official government/institutional web sources as grey literature; verify ACER-indexed theses on the ACER site (ACEReSearch exposes OAI-PMH only; ACER Theses Database has no API as of 2026-04) |
| Chinese scholarship | `opencli cnki search` + English set (`oa,s2,cr`) | deduplicate cross-language records manually |
| DOI / metadata repair | `cr` | publisher landing page |

Reserve `--source all` for explicit exhaustive-recall requests or diagnostics after targeted sets fail; it increases latency and duplicate noise.

## Troubleshooting

- **Too few hits:** Broaden terms, add adjacent disciplinary vocabulary, or add `trove` (Australian) / CNKI via `opencli cnki search` (Chinese scholarship; requires `opencli` on `PATH` and a logged-in browser session).
- **Too many irrelevant hits:** Narrow with population, setting, or method terms, split into separate queries, and prefer a domain provider (`eric`, `pm`).
- **Missing abstracts:** Run `lit details <S2_ID|DOI:10.…>` or inspect the publisher page. You MUST NOT infer or fabricate study findings from titles alone.
- **HTTP 429 / provider error:** Results from healthy providers still commit. Drop the rate-limited provider from subsequent queries in the same burst and retry after a cooldown; set `LITERATURE_CONTACT_EMAIL` (or `USER_EMAIL`) for polite-pool access.
- **Blank venue or `details` 404:** Verify against the PDF front matter and Crossref (`--source cr`) before citing.
- **Repeated runs / evals:** Set `LITERATURE_SEARCH_CACHE=<DIR>` to cache successful provider responses for 24h (`cached` in `providers`); failed responses stay uncached.
- **Provider keys:** You MUST NOT store plaintext API keys in dotenv or project files (credential-leak risk). The CLI reads `OPENALEX_API_KEY_PASS_URI`, `SEMANTIC_SCHOLAR_API_KEY_PASS_URI`, and `TROVE_API_KEY_PASS_URI` lazily from its environment; inject the key values through your secret manager's run wrapper (locator-only dotenv files holding `pass://` locators belong to that wrapper, which resolves them before the CLI starts — the CLI never does). A `continuing anonymously` warning indicates an anonymous search: `credential_not_configured` means the variable is unset or empty, `credential_not_injected` means it still holds an unresolved secret URI, `credential_unavailable` means the wrapper could not resolve it; Trove returns the status without sending a request — fix the injection or fall back to official Australian web sources.
