# Institutional access fallback

Open this reference only when all three conditions hold:

1. The source is selected for full-text reading.
2. `acquire` ([`fulltext.md`](fulltext.md)) returned `institutional_required`, `authentication_required`, `browser_required`, or no verified public full text.
3. Open-access routes (ERIC, PMC, arXiv, institutional repositories, author manuscripts) yielded no validated copy.

This is a single-item fallback through the user's own authenticated institutional browser session.

## Boundaries

- **Entitlement:** You MUST limit access to resources the user is entitled to use.
- **Credentials & secrets:** You MUST NOT store, print, or capture credentials, cookies, session tokens, signed URLs, or proxy secrets, to prevent credential leaks.
- **Access controls:** You MUST NOT bypass access controls, DRM, or anti-bot challenges, or run bulk downloads.
- **Proxy scope:** You MUST use only the user's configured institutional redirector and eligible destination hosts, and MUST NOT proxy arbitrary hosts or invent institution slugs.
- **Storage:** You MUST save downloaded files and access notes inside the active `<PROJECT>` directory and MUST NOT write into `<SKILL_ROOT>`, because the skill directory is shared and version-controlled.

## OpenAthens / library proxy pattern

```abnf
openathens-url = %s"https://go.openathens.net/redirector/" institution %s"?url=" pct-encoded-url
```

Treat `institution` and eligible host lists as user-supplied configuration.

## Per-source sequence

1. Start from the DOI or verified `landing_page_url`.
2. Confirm the landing page matches the intended title, authors, and year.
3. If the host is covered by the configured proxy, open the proxied URL in the user's authenticated browser session.
4. Locate an explicit full-text control (`PDF`, `View PDF`, `Download PDF`, `Full Text PDF`); skip citation/RIS/BibTeX export links.
5. Download into `<PROJECT>/papers/` and verify the file is a readable PDF for the intended source.
6. Register via `attach <ID> --file <PDF> --trusted-source <STABLE_HTTPS_URL> --reason "<EVIDENCE>" --project "<PROJECT>"`. Pass the stable publisher or resolver URL (you MUST NOT record ephemeral authenticated or signed URLs, to prevent credential leaks).

When available and authorized, `/usr/local/bin/opencli read` can supplement browser-assisted retrieval as an external tool outside the bundled CLI.

## Outcomes

| Outcome | Action |
|---|---|
| Verified full text obtained | Register with `attach`; retain local path and stable citation identity |
| Login / SSO prompt shown | Stop and let the user authenticate in the browser (or run the owning login skill, such as `wsu-login`, when configured) |
| Viewer exposes no downloadable file | Ask the user to supply the PDF or keep the source provisional |
| Identity mismatch or corrupted file | Reject the file and return to search/acquisition |
| No entitled access | Record `abstract only` or `unavailable` |

Record host-specific observations in the active project's notes. The only bundled institutional adapter in this skill is [`wsu-access.md`](wsu-access.md), which corresponds to `scripts/literature/institutional.py`.
