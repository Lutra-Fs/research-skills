# WSU Authenticated Retrieval Protocol

Open this reference when `acquire` returns `institutional_required`, `authentication_required`, or `browser_required` for a WSU-entitled publisher PDF or ebook.

Deterministic URL-safety and provider-identity checks live in `scripts/literature/institutional.py`. The agent drives the signed-in browser and calls `access ID --page evidence.json --project DIR` to evaluate observed controls and metadata rather than re-implementing safety checks.

## Scope and boundaries

- **Division of responsibility:** The agent handles navigation, waits, and user handoff; `institutional.py` decides whether an entry URL or provider control is safe and identity-matched.
- **Authentication:** Delegate WSU vUWS sign-in to an optional caller-configured login skill (such as a `wsu-login` helper) when available, or ask the user to sign in manually. Outside an authorized login skill, you MUST NOT enter credentials on the user's behalf; if an unauthenticated login wall appears (with no signed-in Microsoft account tile), stop and ask the user to sign in, then resume.
- **Target scope:** Retrieve only citations already resolved by `acquire` to an institutional route (broad discovery belongs to `search`).
- **State integrity:** Retain the current acquisition status while browser retrieval is pending; register downloaded files only via `attach` (you MUST NOT hand-edit `literature.sqlite` or citation files, to preserve hashing, recovery state, and provenance).

## Prerequisites

- A project record whose latest attempt is `institutional_required`, `authentication_required`, or `browser_required` with DOI/ISBN/title and any surfaced `landing_url` / `candidate_urls` (such as a WSU Alma `uresolver` link).
- A signed-in browser profile (for example, an Ego browser profile prepared by an optional login integration such as `wsu-login` and driven through a borrowed browser session). Once signed in, the profile persists WSU Okta, OpenAthens, and Microsoft Entra cookies.

## Authentication preflight

Open the probed Alma `uresolver` URL and inspect `location.href` and page text:

- **Login wall** (URL matches `signin`, `saml`, `oidc`, `login.openathens.net`, `login.microsoftonline.com`, or page prompts for credentials): stop and ask the user to log into WSU in the browser and reply when ready.
- **Exception (Microsoft account tile):** If `login.microsoftonline.com` displays the *Pick an account* tile with the WSU student account already marked "Signed in", clicking `[data-test-id="<student email>"]` selects the existing session and completes sign-in without credential entry.

## Retrieval paths

Pick the path matching what `acquire` surfaced. Every path concludes with `attach`.

### Path A — WSU Alma resolver (DOI / ISBN → publisher)

Use when `acquire` surfaced an Alma `uresolver` landing or `institutional.is_authenticated_landing_url(url)` returns `True`.

1. Open the Alma resolver entry (or OpenURL built from DOI/ISBN) and verify `institutional.is_authenticated_landing_url(url)`.
2. Read the full-text availability provider links on the resolver page.
3. Follow one provider link for this citation; if it opens a new tab/popup, bind the browser session to that tab.
4. Verify the destination via `institutional.is_wsu_alma_provider_service_url(url, source_url=...)` (Alma service URLs) or `institutional.is_supported_authenticated_provider_page_url(url)` (publisher pages).
5. Locate the explicit PDF control (`Download PDF` / `View PDF`), build a `LandingDownloadControl`, and verify `institutional.is_supported_authenticated_provider_pdf(control, citation=...)`.
   - *Taylor & Francis:* `/doi/epdf/` serves an HTML viewer; use the provider-validated `/doi/pdf/<DOI>?download=true` control.
6. Extract PDF bytes (below) and register via `attach --trusted-source <STABLE_URL> --reason "<EVIDENCE>"`.

#### Extracting PDF bytes from the browser

1. **In-page fetch (primary path on Ego):** Inside the authenticated page context, call `fetch(pdfUrl, {credentials: 'include'})` — Range-probe first (confirming the first 4 bytes equal `37 80 68 70` = `%PDF`), read the response into an `ArrayBuffer`, encode the body to base64 in 32,768-byte subchunks, transfer it out of the page in ~400,000-char slices, decode locally, and verify exact byte length. When the browser `eval` bridge lacks top-level `await`, kick off the async fetch into `window.__result` (storing status, byte length, and base64 payload) and poll until complete.
2. **Native download (alternative backends):** If using a browser backend with a download-wait verb, trigger the PDF URL, wait for the saved file, and pass it to `attach`.

### Path B — OpenAthens AutoProxy (DOI → publisher)

Use when no direct Alma resolver URL exists and the citation has a DOI.

1. Call `institutional.openathens_autoproxy_urls(citation)` → validated `(target_url, runtime_url)` (or `None` if the DOI is unusable).
2. Navigate to `runtime_url` (redirects through WSU SSO to the publisher), then continue from Path A step 4.

### Path C — Ebook Central (whole book or chapters, ISBN)

Use when the citation has an ISBN and an Ebook Central URL (`institutional.is_ebook_central_reader_url(url)` is `True` or RIS `UR` is `detail.action?docID=`). Check the detail page licence line first:

- **"Available for Full Download":** Use *Download Book* to obtain the whole book as one PDF and `attach` it to the `book` record. Record the printed→PDF page offset in `<PROJECT>/recovery-decisions.md` (chapter records in the same project reference that book PDF via the offset; `attach --trusted-source` rejects attaching a whole-book PDF to a `chapter` record because chapter attachments require an exact inclusive page-span count).
- **"Not Available for Full Download"** (VitalSource titles): Only *Download PDF Chapter* is available, subject to the page-shown allowance (*"N pages remaining for PDF print/chapter download (of M)"*). List the TOC first and export only chapters required by the course.

Both buttons call the same two same-origin GET endpoints (verified 2026-11-30 on `docID=6026713`):

```abnf
ecc-url     = %s"/lib/uwsau/printPage-b.action?reader=PDF&op=" ecc-op
              %s"&ct=&chaptId=" chapt-id %s"&rds=chapter&docID=" doc-id
              %s"&fromDD=1&st=" pdf-start %s"&ed=" pdf-end
ecc-op      = %s"validate" / %s"toPDF"
chapt-id    = 1*DIGIT          ; from TOC row chapter_level_<n> / tool_chapterdownload_<doc>_<ppg>_<n>
doc-id      = 1*DIGIT
pdf-start   = 1*DIGIT          ; 1-based physical PDF page index (ppg)
pdf-end     = 1*DIGIT          ; pdf-start + chapter-length - 1
```

- **Physical vs. printed pages:** `st` and `ed` must be **physical PDF page indexes** (`ppg`). Passing printed TOC labels ("pp 1-23") causes `validate` to return `FAILURE` (*"To print pages from the Intro or Back…"*) and `toPDF` to emit a 0-byte PDF. Derive the offset from the first chapter's `ppg` minus its printed start page.
- **Validation & download:** `op=validate` returns JSON (`FAILURE` indicates an invalid span). `op=toPDF` returns `application/pdf`; stream it via the in-page fetch method above.
- **Verification:** Confirm PDF page count equals `ed - st + 1` and first/last pages display the expected printed labels, then `attach` with `--trusted-source <detail.action URL>` and the span in `--reason`.
- **Auth quirk:** Ebook Central authenticates via OpenAthens → Microsoft Entra (separate from Okta vUWS sign-in, such as an optional `wsu-login` helper's passkey flow). Once the profile selects `[data-test-id="<student email>"]` on `login.microsoftonline.com`, the cookie persists across runs.

### Path D — Explicit scholarly page metadata

Pass bounded page evidence (`page_url`, `metadata_dois`, `citation_pdf_urls`, `application_pdf_links`, `embed_urls`, or exact `controls`) to `access ID --page evidence.json --project DIR` to obtain validated candidates, then download and verify before `attach`.

## Manual fallback and registration

If none of Paths A–D applies or a publisher platform (such as ScienceDirect) blocks browser automation, keep the unresolved status visible, log the decision in project notes, and ask the user to download the PDF manually (you MUST NOT force an unsanctioned generic DOM scrape, which risks downloading the wrong work or bypassing provider identity checks).

Register verified institutional files with:

```bash
python3 "<SKILL_ROOT>/scripts/literature/cli.py" attach <ID> --file <PDF> \
  --trusted-source <STABLE_HTTPS_URL> \
  --reason "Verified entitled title, edition, and requested chapter/span" \
  --project <DIR>
```

Use ordinary `attach` (without `--trusted-source`) for public files so full bibliographic identity matching runs.
