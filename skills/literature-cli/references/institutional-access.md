# Institutional access: adapter plugin contract and authenticated fallback

Open this reference when any of these hold:

1. You are writing, installing, or debugging an institutional adapter plugin (`doctor` reports `institutional_adapter.valid: false`, or `access` says no adapter is configured).
2. The source is selected for full-text reading, `acquire` ([`fulltext.md`](fulltext.md)) returned `institutional_required`, `authentication_required`, `browser_required`, or no verified public full text, and open-access routes (ERIC, PMC, arXiv, institutional repositories, author manuscripts) yielded no validated copy.

This is a single-item fallback through the user's own authenticated institutional browser session. Deterministic URL-safety and provider-identity checks live in `scripts/literature/institutional.py`. The agent drives the signed-in browser and calls `access ID --page evidence.json --project DIR` to evaluate observed controls and metadata rather than re-implementing safety checks.

## Institutional adapter plugin

Nothing institution-specific is compiled into the CLI. University gateways differ in *behaviour* (which vendor stack signs you in, which resolver and redirector hosts the institution owns, which reader route it is entitled to), so an institution is described by a small Python plugin that subclasses `InstitutionalAdapter`, not by a data file. `institutional.py` stays institution-generic: it runs the shared safety checks (public HTTPS on port 443, no userinfo, no credential-bearing query anywhere including nested redirect targets, DNS resolved to a global address), implements the vendor protocols every institution running the same vendor reuses (OpenAthens, Alma, Ebook Central), and then asks the active adapter one question per gate.

### Resolution order

1. `LITERATURE_INSTITUTION_PLUGIN`, when set and non-empty, must name an existing Python file that loads to a valid adapter. A missing or invalid file fails loud (`invalid_institution_adapter`, exit `1`); the CLI never falls back to another location.
2. Otherwise `~/.config/literature-cli/adapter.py` is used when that file exists. A missing file means *unconfigured*: every institutional gate stays closed (fail-closed) and `access` returns `entry_url: null` with a `next_action` naming both locations. A present-but-broken file fails loud exactly like case 1.

**Security boundary:** the CLI never imports Python from the project directory, the current working directory, or any other implicit location. Only the two paths above are trusted, because an adapter is executable code that runs inside the CLI process. Keep private adapters in a private skill or another user-owned directory and point the env var at them (a symlink to `~/.config/literature-cli/adapter.py` also works); never commit institution values to this repository.

`doctor` reports the outcome in `data.institutional_adapter` (`configured`, `valid`, `id`, `label`, `source` = `environment` or `default_path`, `path`, `login_skill`, `error`) and exits `1` for an invalid configured plugin. `sources` summarises the loaded adapter in `data.institutional` (a string).

### The `InstitutionalAdapter` contract

```python
import institutional  # the host module; adapters run inside the literature-cli runtime

class MyInstitution(institutional.InstitutionalAdapter):
    id = "my-institution"                      # required, non-empty
    label = "My University"                    # optional
    login_skill = "my-login"                   # optional owning login skill
    browser_hints = ("mysso.", "idp.my.edu")   # optional, >= 3 chars each; merged into the browser-URL gate

    def is_landing_url(self, url: str) -> bool: ...                                  # landings, resolver, redirector, reader routes
    def is_provider_service_url(self, url: str, *, source_url: str) -> bool: ...     # one same-origin service handoff
    def is_reader_url(self, url: str) -> bool: ...                                   # stable ebook reader route
    def entry_urls(self, *, doi: str | None = None, isbn: str | None = None,
                   title: str | None = None) -> dict[str, str] | None: ...            # {"runtime_url", "recorded_url"} or None

ADAPTER = MyInstitution()   # or: def create_adapter() -> institutional.InstitutionalAdapter
```

Every method is optional and defaults to fail-closed (`False` / `None`). The host has already verified a URL is a public HTTPS URL on the default port with no userinfo and no credential-bearing query (including encoded redirect targets) before any method runs; a method only decides whether the host, path, and query belong to the institution. `entry_urls` returns `{"runtime_url": <navigate>, "recorded_url": <stable URL to record>}` or `None`; the host normalises the DOI before calling it (so `doi` is a canonical lower-case `10.…` value or `None`) and drops any entry whose URLs fail the shared safety gate or whose `runtime_url` the same adapter would not accept as a landing URL.

Validation at load time is deliberately light and fail-loud: the module must export `ADAPTER` or `create_adapter()` returning an `InstitutionalAdapter` instance; `id` must be a non-empty string; `label` and `login_skill` must be `None` or non-empty strings; `browser_hints` must be an iterable of strings of at least 3 characters; the four methods, when overridden, must be callable. Anything else raises `InstitutionAdapterError` naming the file and the field, and every gate keeps failing loud until the plugin is fixed.

### Vendor helpers an adapter composes

Vendor protocols are not institution quirks, so the host implements each one once as a public helper. An adapter declares only its own tenant, hosts, paths and IDs and composes them; it imports public names from `institutional` and never `acquisition` or a `_`-prefixed helper. Every helper verifies the default HTTPS origin itself, so it is also safe on a nested redirect target the core has not pre-checked.

| Helper | Accepts |
|---|---|
| `is_openathens_redirector_url(url, *, tenant, host="go.openathens.net")` | `https://<host>/redirector/<tenant>`; a nested `url` target must be exactly one cleanly decoded canonical public HTTPS URL (syntactically and by DNS), free of credential-bearing queries, and never a redirector URL itself |
| `openathens_entry_urls(doi, *, tenant, host="go.openathens.net")` | `"runtime_url"` = that redirector entry for the DOI, `"recorded_url"` = `https://doi.org/<DOI>`; `None` for a DOI that does not normalise cleanly |
| `is_alma_resolver_url(url, *, resolver_host, resolver_path)` | The institution's exact OpenURL resolver page, no params or fragment |
| `is_alma_provider_service_url(url, *, source_url, resolver_host, resolver_path, institution_id, customer_id)` | The same-origin `/view/action/uresolver.do?operation=resolveService&institutionId=…&customerId=…&package_service_id=…` handoff found on an accepted resolver page: exactly those four keys once each, the institution's own IDs, numeric package service ID |
| `ebook_central_doc_id(url, *, slug)` / `is_ebook_central_reader_url(url, *, slug)` | `https://ebookcentral.proquest.com/lib/<slug>/reader.action` with exactly one `docID` (1–12 digits), optional `ppg` (1–7 digits) and `c` (`[A-Za-z0-9_-]{1,32}`), no other query key; the first returns the `docID` or `None` |

```python
from urllib.parse import urlparse
from institutional import (InstitutionalAdapter, ebook_central_doc_id, is_alma_provider_service_url,
                           is_alma_resolver_url, is_openathens_redirector_url, openathens_entry_urls)

class MyInstitution(institutional.InstitutionalAdapter):
    id = "my-institution"
    def is_landing_url(self, url):
        host = (urlparse(url).hostname or "").casefold().rstrip(".")
        return (self.is_reader_url(url) or host in LANDING_HOSTS
                or is_openathens_redirector_url(url, tenant=OPENATHENS_TENANT)
                or is_alma_resolver_url(url, resolver_host=ALMA_HOST, resolver_path=ALMA_PATH))
    def is_provider_service_url(self, url, *, source_url):
        return is_alma_provider_service_url(url, source_url=source_url, resolver_host=ALMA_HOST,
                                            resolver_path=ALMA_PATH, institution_id=INST_ID, customer_id=CUST_ID)
    def is_reader_url(self, url):
        return ebook_central_doc_id(url, slug=EBOOK_CENTRAL_SLUG) is not None
    def entry_urls(self, *, doi=None, isbn=None, title=None):
        return openathens_entry_urls(doi, tenant=OPENATHENS_TENANT)

ADAPTER = MyInstitution()
```

For a vendor the host does not cover (an EZproxy prefix, a different redirector), compose the public URL-safety primitives instead of re-implementing them: `institutional.is_public_https_url` (default-port HTTPS origin on a syntactically public host, no DNS), `institutional.is_resolved_public_https_url` (DNS resolved to global addresses only) and `institutional.contains_secret_query` (credential-bearing path, query or fragment, including encoded nested URLs). The anonymous `tests/fixtures/example_adapter.py` is a complete reference implementation.

### What an adapter decides

| Decision | Observe it on |
|---|---|
| Landing hosts (`is_landing_url`) | The library's catalogue, subject-guide, Primo/Alma discovery, and Leganto hostnames the user is entitled to use |
| OpenURL resolver (`is_landing_url`) | The link the catalogue hands to the resolver (`https://<host>/view/uresolver/<institution code>/openurl?...`); require the exact host and path |
| Full-text service handoff (`is_provider_service_url`) | The service link on a resolver page (`/view/action/uresolver.do?operation=resolveService&institutionId=...&customerId=...&package_service_id=...`); require the same origin as an accepted resolver page, the exact path, exactly those four keys, and the institution's own IDs |
| Redirector (`is_landing_url`, `entry_urls`) | The redirector URL after a signed-in redirect (`https://go.openathens.net/redirector/<tenant>?url=...`); require exactly one `url` target that is itself a canonical public HTTPS URL and never another redirector |
| Reader route (`is_reader_url`) | The stable reader URL for any entitled ebook (`https://ebookcentral.proquest.com/lib/<slug>/reader.action?docID=...`); allow only the `docID`, `ppg`, and `c` parameters |
| `browser_hints` | Fragments that mark a URL as needing the signed-in browser (for example the SSO or proxy hostname); substring-matched against lower-cased URLs by `acquisition._is_browser_url` alongside the vendor-generic hints (`openathens`, `ezproxy`, `login`, `signin`, `shibboleth`); never anything secret |
| `login_skill` | The owning login skill that prepares the signed-in browser profile, if one exists |

Validate with `doctor` (expect `institutional_adapter.valid: true`) before any retrieval.

## Scope and boundaries

- **Division of responsibility:** The agent handles navigation, waits, and user handoff; `institutional.py` and the active adapter decide whether an entry URL or provider control is safe and identity-matched.
- **Entitlement:** You MUST limit access to resources the user is entitled to use.
- **Authentication:** Delegate institutional sign-in to the adapter's `login_skill` when configured, or ask the user to sign in manually. Outside an authorized login skill, you MUST NOT enter credentials on the user's behalf; if an unauthenticated login wall appears (with no signed-in account tile), stop and ask the user to sign in, then resume.
- **Credentials & secrets:** You MUST NOT store, print, or capture credentials, cookies, session tokens, signed URLs, or proxy secrets.
- **Access controls:** You MUST NOT bypass access controls, DRM, or anti-bot challenges, or run bulk downloads.
- **Proxy scope:** You MUST use only the adapter's redirector and eligible destination hosts, and MUST NOT proxy arbitrary hosts or invent institution slugs.
- **Target scope:** Retrieve only citations already resolved by `acquire` to an institutional route (broad discovery belongs to `search`).
- **State integrity:** Retain the current acquisition status while browser retrieval is pending; register downloaded files only via `attach` (you MUST NOT hand-edit `literature.sqlite` or citation files, to preserve hashing, recovery state, and provenance).
- **Storage:** You MUST save downloaded files and access notes inside the active `<PROJECT>` directory and MUST NOT write into `<SKILL_ROOT>`, because the skill directory is shared and version-controlled.

## Prerequisites

- An adapter whose `doctor` status is `configured: true, valid: true`.
- A project record whose latest attempt is `institutional_required`, `authentication_required`, or `browser_required` with DOI/ISBN/title and any surfaced `landing_url` / `candidate_urls` (such as an Alma `uresolver` link).
- A signed-in browser profile prepared by the adapter's `login_skill` (or by the user signing in manually) and driven through a borrowed browser session. Once signed in, the profile persists the institution's SSO, OpenAthens, and Microsoft Entra cookies.

## Authentication preflight

Open the probed resolver or `landing_url` and inspect `location.href` and page text:

- **Login wall** (URL matches `signin`, `saml`, `oidc`, `login.openathens.net`, `login.microsoftonline.com`, or the page prompts for credentials): stop and ask the user to log into the institution in the browser and reply when ready.
- **Exception (Microsoft account tile):** If `login.microsoftonline.com` displays the *Pick an account* tile with the institution account already marked "Signed in", clicking `[data-test-id="<account email>"]` selects the existing session and completes sign-in without credential entry. This is the only interaction you MAY perform on a login page.
- **Split identities:** Some services authenticate through different identity providers (an institutional SSO for some, OpenAthens → Microsoft Entra for others); run the `login_skill` for the former and let the account tile or the user handle the latter. Cookies for both persist across runs.

## Redirector / library proxy pattern

```abnf
entry-url      = %s"https://" redirector-host %s"/redirector/" tenant %s"?url=" pct-encoded-url
redirector-host = adapter-owned host     ; go.openathens.net for an OpenAthens tenant
tenant          = adapter-owned path segment
pct-encoded-url = %s"https%3A%2F%2Fdoi.org%2F" doi   ; the recorded_url
```

`institutional.authenticated_entry_urls(doi=...)` asks the active adapter for exactly one such entry from a citation DOI (or returns `None` without a DOI or with no adapter configured) and `access` surfaces it as `entry_url`, with the stable `https://doi.org/<DOI>` form as `recorded_url` (the URL to record in notes and `attach --trusted-source`).

## Retrieval paths

Pick the path matching what `acquire` surfaced. Every path concludes with `attach`.

### Path A — Alma resolver (DOI / ISBN → publisher)

Use when `acquire` surfaced an Alma `uresolver` landing or `institutional.is_authenticated_landing_url(url)` returns `True`.

1. Open the resolver entry (or OpenURL built from DOI/ISBN) and verify `institutional.is_authenticated_landing_url(url)`.
2. Read the full-text availability provider links on the resolver page.
3. Follow one provider link for this citation; if it opens a new tab/popup, bind the browser session to that tab.
4. Verify the destination: an Alma full-text service handoff via `institutional.is_authenticated_provider_service_url(url, source_url=...)`; for a publisher page, continue to step 5, where `is_supported_authenticated_provider_pdf` accepts a control only when its `page_url` is a proven provider landing route (Informit, Taylor & Francis Online, Wiley Online Library, ScienceDirect) carrying the same identity as the PDF.
5. Locate the explicit PDF control (`Download PDF` / `View PDF`), build a `LandingDownloadControl`, and verify `institutional.is_supported_authenticated_provider_pdf(control, citation=...)`.
   - *Taylor & Francis:* `/doi/epdf/` serves an HTML viewer; use the provider-validated `/doi/pdf/<DOI>?download=true` control.
6. Extract PDF bytes (below) and register via `attach --trusted-source <STABLE_URL> --reason "<EVIDENCE>"`.

#### Extracting PDF bytes from the browser

1. **In-page fetch (primary path whenever the browser bridge can run page-context JavaScript):** Inside the authenticated page context, call `fetch(pdfUrl, {credentials: 'include'})`. Range-probe first (the first four bytes must be `25 50 44 46`, `%PDF`), read the response into an `ArrayBuffer`, encode the body to base64 in 32,768-byte subchunks, transfer it out of the page in ~400,000-char slices, decode locally, and verify exact byte length. When the browser `eval` bridge lacks top-level `await`, kick off the async fetch into `window.__result` (storing status, byte length, and base64 payload) and poll until complete.
2. **Native download (alternative backends):** If using a browser backend with a download-wait verb, trigger the PDF URL, wait for the saved file, and pass it to `attach`.

### Path B — Redirector entry (DOI → publisher)

Use when no direct resolver URL exists, the active adapter builds a redirector entry (OpenAthens-style), and the citation has a DOI.

1. `lit access <ID>` returns `entry_url` / `recorded_url` from `institutional.authenticated_entry_urls(doi=...)` (both `null` if the DOI is unusable or the entry fails the safety gate).
2. Navigate to `entry_url` (redirects through institutional SSO to the publisher), then continue from Path A step 4.

### Path C — Ebook Central (whole book or chapters, ISBN)

Use when the citation has an ISBN and an Ebook Central URL (`institutional.is_authenticated_reader_url(url)` is `True` or RIS `UR` is `detail.action?docID=`). Check the detail page licence line first:

- **"Available for Full Download":** Use *Download Book* to obtain the whole book as one PDF and `attach` it to the `book` record. Record the printed→PDF page offset in `<PROJECT>/recovery-decisions.md` (chapter records in the same project reference that book PDF via the offset; `attach --trusted-source` rejects attaching a whole-book PDF to a `chapter` record because chapter attachments require an exact inclusive page-span count).
- **"Not Available for Full Download"** (VitalSource titles): Only *Download PDF Chapter* is available, subject to the page-shown allowance (*"N pages remaining for PDF print/chapter download (of M)"*). List the TOC first and export only chapters required by the course.

Both buttons call the same two same-origin GET endpoints on the adapter's reader-route `<slug>` (observed 2026-11-30):

```abnf
ecc-url     = %s"/lib/" slug %s"/printPage-b.action?reader=PDF&op=" ecc-op
              %s"&ct=&chaptId=" chapt-id %s"&rds=chapter&docID=" doc-id
              %s"&fromDD=1&st=" pdf-start %s"&ed=" pdf-end
ecc-op      = %s"validate" / %s"toPDF"
slug        = the /lib/<slug>/ segment of the adapter's reader route
chapt-id    = 1*DIGIT          ; from TOC row chapter_level_<n> / tool_chapterdownload_<doc>_<ppg>_<n>
doc-id      = 1*DIGIT
pdf-start   = 1*DIGIT          ; 1-based physical PDF page index (ppg)
pdf-end     = 1*DIGIT          ; pdf-start + chapter-length - 1
```

- **Physical vs. printed pages:** `st` and `ed` must be **physical PDF page indexes** (`ppg`). Passing printed TOC labels ("pp 1-23") causes `validate` to return `FAILURE` (*"To print pages from the Intro or Back…"*) and `toPDF` to emit a 0-byte PDF. Derive the offset from the first chapter's `ppg` minus its printed start page.
- **Validation & download:** `op=validate` returns JSON (`FAILURE` indicates an invalid span). `op=toPDF` returns `application/pdf`; stream it via the in-page fetch method above.
- **Verification:** Confirm PDF page count equals `ed - st + 1` and first/last pages display the expected printed labels, then `attach` with `--trusted-source <detail.action URL>` and the span in `--reason`.
- **Auth quirk:** Ebook Central usually authenticates via OpenAthens → Microsoft Entra rather than the institutional SSO; once the account tile on `login.microsoftonline.com` has been selected, the cookie persists across runs.

### Path D — Explicit scholarly page metadata

Pass bounded page evidence (`page_url`, `metadata_dois`, `citation_pdf_urls`, `application_pdf_links`, `embed_urls`, or exact `controls`) to `access ID --page evidence.json --project DIR` to obtain validated candidates, then download and verify before `attach`. This path does not need an institutional adapter.

## Per-source sequence

1. Start from the DOI or verified `landing_page_url`.
2. Confirm the landing page matches the intended title, authors, and year.
3. If the host is covered by the configured redirector or landing hosts, open the proxied URL in the user's authenticated browser session.
4. Locate an explicit full-text control (`PDF`, `View PDF`, `Download PDF`, `Full Text PDF`); skip citation/RIS/BibTeX export links.
5. Download into `<PROJECT>/papers/` and verify the file is a readable PDF for the intended source.
6. Register via `attach <ID> --file <PDF> --trusted-source <STABLE_HTTPS_URL> --reason "<EVIDENCE>" --project "<PROJECT>"`. Pass the stable publisher or resolver URL (you MUST NOT record ephemeral authenticated or signed URLs, to prevent credential leaks).

When available and authorized, `opencli read` can supplement browser-assisted retrieval as an external tool outside the bundled CLI.

## Outcomes

| Outcome | Action |
|---|---|
| Verified full text obtained | Register with `attach`; retain local path and stable citation identity |
| No adapter configured | Install an adapter plugin at one of the two locations above (or point `LITERATURE_INSTITUTION_PLUGIN` at one), run `doctor`, then rerun `access` |
| Adapter invalid (`doctor` exits `1`) | Fix the named field in the plugin file; never unset the variable to silence it unless the adapter is genuinely unwanted |
| Login / SSO prompt shown | Stop and let the user authenticate in the browser (or run the adapter's `login_skill` when configured) |
| Viewer exposes no downloadable file | Ask the user to supply the PDF or keep the source provisional |
| Identity mismatch or corrupted file | Reject the file and return to search/acquisition |
| No entitled access | Record `abstract only` or `unavailable` |

## Manual fallback and registration

If none of Paths A–D applies or a publisher platform (such as ScienceDirect) blocks browser automation, keep the unresolved status visible, log the decision in project notes, and ask the user to download the PDF manually (you MUST NOT force an unsanctioned generic DOM scrape, which risks downloading the wrong work or bypassing provider identity checks).

Register verified institutional files with:

```bash
lit attach <ID> --file <PDF> \
  --trusted-source <STABLE_HTTPS_URL> \
  --reason "Verified entitled title, edition, and requested chapter/span" \
  --project <DIR>
```

Use ordinary `attach` (without `--trusted-source`) for public files so full bibliographic identity matching runs. Record host-specific observations in the active project's notes.
