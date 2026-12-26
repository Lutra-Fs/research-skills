# Zotero Local API — Notes Used by This Skill

Facts about the local HTTP services that `scripts/zotero.py` relies on.
Base URL `http://127.0.0.1:23119` (override with `ZOTERO_LOCAL_BASE_URL`).
The local API and the connector server share this one port. **Reads** under
`/api/users/0` need no API key; **writes** (Zotero 10+) need a local API key
from `POST /api/local/authorize` (see below). Connector endpoints
(`/connector/*`) need no key at all. The **Better BibTeX** plugin (when
installed) also serves its endpoints (`/better-bibtex/*`) on this same port
— its old standalone port 23319 answered connection-refused on the BBT 9 /
Zotero 10 builds observed, so expect it there and re-probe before relying on
either port.

Statements below that are pinned to a version (10.0.1, BBT 9.0.63) describe
what was observed on that build; re-probe with `probe` / `status` before
building on a presence or absence elsewhere.

## Request headers

| Header | Value | Applies to | Notes |
|---|---|---|---|
| `Zotero-API-Version` | `3` | every `/api/*` request | attached automatically by the CLI |
| `X-Zotero-Connector-API-Version` | `3` | every `/connector/*` and `/better-bibtex/*` request | attached automatically by the CLI |
| `Zotero-Server-ID` | value of the response header from `GET /api/` | every local-API **write** and the authorize POST | missing → 428; wrong → 412; cached in auth.json. Read responses also carry it (`status` compares it against the stored credential) |
| `Zotero-API-Key` | key returned by `/api/local/authorize` | every local-API **write** | missing/invalid → 401 (alternative: `Authorization: Bearer` or `?key=`) |
| `If-Unmodified-Since-Version` | item/collection `version` | PATCH-style updates | version conflict → 412 |
| `Content-Type: application/json` | — | JSON POST/PATCH/PUT bodies (authorize, writes, detect, saveItems, updateSession, getSelectedCollection, BBT json-rpc) | |
| `Content-Type: text/plain` | — | `POST /connector/import` | body is the raw BibTeX/RIS text |

Response headers worth reading: `Total-Results` (pagination totals),
`X-Zotero-Version`, `Zotero-API-Version`, `Zotero-Schema-Version`,
`Zotero-Server-ID` (on `/api/*`; the CLI caches it for writes),
`Last-Modified-Version`, `Content-Type`.

## Authorization flow (write path)

1. `GET /api/` → read the `Zotero-Server-ID` response header.
2. `POST /api/local/authorize` with headers `Zotero-Server-ID` +
   `Content-Type: application/json` and body `{"appName": "zotero-skill"}`.
   **A dialog pops up in the Zotero window** and the request blocks until
   the user clicks Allow / Always Allow / Deny (allow up to ~120 s).
   Response: `{"key": "<32 chars>", "remember": bool}`. Rate limit:
   5 requests/min → 429 + `Retry-After`. "Always Allow" persists the grant
   in the Zotero profile (`localAPIKeys.json`); users can clear write
   authorizations in Zotero's settings. The key has **no per-library
   scope** — it can write every writable library.
3. The CLI stores the key in `~/.config/zotero-skill/auth.json`
   (dir 0700 / file 0600; fields: `server_id`, `api_key`, `app_name`,
   `authorized_at`, `scopes`, `remember`, `base_url`). Override with
   `--auth-file` or `$ZOTERO_SKILL_AUTH_FILE`.
4. Every write sends `Zotero-Server-ID` + `Zotero-API-Key`. `401` → re-run
   `authorize`; `412` → server id mismatch (different Zotero instance) or a
   version conflict on PATCH → re-run; `429` → honor `Retry-After`.

## Routes this skill actually calls

| Method | Path | Query / body | Used by |
|---|---|---|---|
| GET | `/api/` | — | `status`, `restart` polling, `authorize` (server id) |
| GET | `/api/schema`, `/api/itemTypes`, `/api/itemFields`, `/api/creatorFields` | — | `probe` |
| GET | `/api/users/0/collections` and `/collections/top` | — | `collections`, `probe` |
| GET | `/api/users/0/items/top` | `sort=title&direction=asc` | `inventory` |
| GET | `/api/users/0/items/top` | `q=<text>` | `search`, `cite --query`, `web-save` verification |
| GET | `/api/users/0/items` (or `/items/top`, or `/collections/<key>/items/top`) | `format=csljson[&limit=N]` | `export-csljson` — CSL JSON array; each regular item carries `citation-key` (the Better BibTeX citekey when BBT is installed) |
| GET | `/api/users/0/items` | `format=csljson&itemKey=K1,K2` (chunks of 50) | citation-key resolution for `search --with-bibtex-keys` and `bbt-citekeys`. NB: the csljson format carries no Zotero item keys and the server re-orders responses (an `itemKey` list is re-sorted and children are included), so results are joined by title; ambiguous titles fall back to the per-item BibTeX export |
| GET | `/api/users/0/items` | `itemType=annotation[&tag=T][&limit=N]` | `annotations` (library scope) — annotation child items with `annotationType`/`annotationText`/`annotationComment`/`annotationColor`/`annotationPageLabel`/`parentItem` |
| GET | `/api/users/0/collections/<collectionKey>/items` | `itemType=annotation` | `annotations --collection` |
| GET | `/api/users/0/items/<itemKey>/children` (+ attachment children) | — | `children`; `annotations --item` walks the item's attachments |
| GET | `/api/users/0/searches` | — | `searches`, `probe` |
| GET | `/api/users/0/searches/<searchKey>/items` | — | `search --saved` (saved-search execution; local-API-only capability the web API lacks) |
| GET | `/api/users/0/items/top` | `include=data,citation&style=<style>` | `citations` |
| GET | `/api/users/0/items` (or `/items/top`) | `format=bibtex&sort=title&direction=asc&limit=100&start=<N>` | `export-bibtex`, `sync-bib` (library-wide, paginated) |
| GET | `/api/users/0/items` | `itemKey=<KEY>&format=bibtex&limit=100` | single-item BibTeX export |
| GET | `/api/users/0/items/<itemKey>` | — | `cite --item-key`; version pre-fetch for item writes |
| GET | `/api/users/0/items/<itemKey>/fulltext` | — | `fulltext` |
| PUT | `/api/users/0/items/<attachmentKey>/fulltext` | JSON `{content, indexedPages?, totalPages?}` → 204 | `set-fulltext` (write; `--yes` gated) — replaces the derived full-text index |
| GET | `/api/users/0/items/<attachmentKey>/file/view/url` | — | `file-url` |
| GET | `/api/users/0/tags` | — | `tags`, `probe` |
| GET | `/api/users/0/groups` | — | `groups`, `probe` |
| GET | `/api/users/0/fulltext` | `since=0` | `probe` |
| GET | `/api/users/0/collections/<collectionKey>` | — | version pre-fetch for collection writes |
| POST | `/api/local/authorize` | JSON `{"appName": "zotero-skill"}` + `Zotero-Server-ID` header | `authorize` |
| POST | `/api/users/0/items` | JSON array of new item objects (`[{itemType, title, creators, tags, collections, …}]`) | `item-create` |
| PATCH | `/api/users/0/items/<itemKey>` | JSON partial fields + `If-Unmodified-Since-Version` | `item-update`, `tag-delete`, `bbt-citekeys --pin` (writes the `Citation Key:` line into `extra`) |
| DELETE | `/api/users/0/items/<itemKey>` | — | `item-delete` (moves to trash) |
| POST | `/api/users/0/collections` | JSON `[{name, parentCollection?}]` | `collection-create` |
| PATCH | `/api/users/0/collections/<collectionKey>` | JSON partial fields + `If-Unmodified-Since-Version` | `collection-update` |
| DELETE | `/api/users/0/collections/<collectionKey>` | — | `collection-delete` |
| POST | `/connector/getSelectedCollection` | JSON `{}` | `selected-target`, `web-save --collection` target resolution |
| POST | `/connector/import` | `?session=<id>`, text/plain body | `import-bibtex`, `import-ris` |
| POST | `/connector/detect` | JSON `{uri, html, cookie?}` | `web-detect`; advisory stage of `web-save` |
| POST | `/connector/saveItems` | JSON `{sessionID, uri, items: […connector item objects…]}` → 201 | `web-save` |
| POST | `/connector/updateSession` | JSON `{sessionID, target?, tags?, note?}` (`target` = treeViewID like `L1`/`C23`) | `web-save` (`--collection`/`--tags`) |
| GET | `/better-bibtex/cayw` | `?probe=true` → 200 `ready` | `status`/`probe` BBT liveness. You MUST pass `probe=true` (a bare call opens the cite-as-you-write picker UI) |
| POST | `/better-bibtex/json-rpc` | JSON-RPC 2.0 `{"method":"item.export","params":{"citekeys":[…],"translator":"bibtex"}}` | `bbt-citekeys` verification, `cite` BBT entry source. Accepts **citekeys only** (item keys → `-32602 not found`); needs an open Zotero window; errors come back HTTP 200 with a JSON-RPC `error` envelope |
| GET | `/connector/ping` | — | `status`, `probe` |

Item/collection keys are percent-quoted before being placed in a path
segment. Batch endpoints accept ≤50 objects per request (this skill sends
one at a time).

## Behavior points that matter

- **Read vs write.** Zotero 10+ makes the local API a full read/write API.
  Reads (everything this skill did before v0.2.0) need no key. Writes —
  items/collections via POST/PATCH/DELETE and the full-text index via
  PUT — require the dual `Zotero-Server-ID` + `Zotero-API-Key` headers
  obtained through the authorize flow above; the write commands print a
  planned-change summary and refuse without `--yes`. Connector endpoints
  (import, detect, saveItems, updateSession) need no key: the save target
  is whatever the Zotero UI has selected unless `updateSession` retargets
  it.
- **Delete semantics.** `DELETE …/items/<key>` and
  `DELETE …/collections/<key>` move the object to the Zotero trash
  (recoverable there). There is **no** permanent-delete endpoint in the
  10.0.1 local API (`emptyTrash` was absent when probed). `tag-delete` in this
  skill removes a tag from one item via PATCH of the item's tag list — the
  library-wide `DELETE /api/users/0/tags?tag=…` route exists but is
  deliberately unused.
- **Session progress.** `/connector/sessionProgress` was absent in Zotero
  10.0.1 (404 when probed, and not present in that version's server source), so
  `web-save` verifies each item through a pre-save key baseline and post-save
  local API read-back (`GET /api/users/0/items/top` or `/api/groups/<groupID>/items/top` with `?q=<title>&sort=dateAdded&direction=asc&limit=100&start=N`, a few retries). It excludes
  pre-existing keys and checks supplied URL/tags and exposed collection keys.
  Opaque connector targets cannot establish collection membership and are
  reported as unknown (you MUST NOT infer membership from a matching title).
  Baseline and read-back searches must reach their pagination endpoint; 20-page
  exhaustion, overlapping keys, or changed totals/versions produce unknown. A
  lost save response keeps the session with `accepted:null` and `retry_safe:false`.
  Connector sessions are garbage-collected after ~10 minutes.
- **Pagination.** The whole-library BibTeX export paginates:
  `limit=100`, `start` stepping by 100, stopping once the entries received so
  far reach `Total-Results` (so an exact multiple of 100 costs no trailing
  empty request; fallback when the header is missing: stop once a page holds
  fewer than 100 entries). `EXPORT_PAGE_CEILING` (500 pages) is the hard stop
  against a server that ignores `start`; reaching it with results still
  outstanding is an error, never a silently truncated `.bib`.
  `inventory`, text search, and saved search
  accept optional `--limit N`/`--start N` and make one windowed request.
  Web-save verification also paginates candidates (20-page cap), with incomplete
  results treated as unverified. Other list commands preserve their documented
  single-request behavior.
  The local API **defaults to returning the full result set**
  (no server-side pagination) and imposes **no rate limit** (per Zotero's
  local API docs); conditional requests with
  `If-Modified-Since-Version` → 304 are available.
- **Single-item BibTeX.** Done via `GET /api/users/0/items?itemKey=…&format=bibtex`
  rather than a per-item format endpoint; the citation key is parsed from the
  first `@type{key,` line.
- **Error surface.** When Zotero is not running (or the local API pref is
  off) connections fail at the transport layer — the CLI reports
  `status=None` plus the transport error instead of an HTTP code. HTTP 4xx/5xx
  keep their code and a short body excerpt; write-path 401/412/428/429 get
  authorize-specific guidance.
  Every subcommand accepts `--json`. With it, failure objects go to stderr
  with `ok:false` and an `error.type`/`error.message` pair (`usage_error` /
  `command_failed` / `partial_result`), the prose the command printed first
  (`Planned change:` blocks, `[warning]` lines) stays on stderr above that
  object, and success payloads are unchanged on stdout. An unexpected
  exception inside the tool also surfaces as a `command_failed` object
  rather than a traceback.
- **No Atom output.** `format=atom` → 501. The local API's `format=`
  parameter otherwise offers the full web-API export set: `json` (default),
  `bib` (HTML bibliography), `keys` (item keys, one per line), `versions`
  (`{key: version}` — useful for incremental reconciliation), `bibtex`,
  `biblatex`, `bookmarks`, `coins`, `csljson`, `csv`, `mods`, `refer`,
  `rdf_bibliontology`, `rdf_dc`, `rdf_zotero`, `ris`, `tei`, `wikipedia`.
  This skill uses `json`, `bibtex`, and `csljson`; `include=citation` (with
  `style=`/`locale=`) powers `citations`, and a missing style is
  auto-downloaded server-side.
- **csljson quirks.** `format=csljson` responses carry no Zotero item keys
  (`id` and `citation-key` are the citekey), the server re-orders results
  independently of the request order, and an `itemKey=` restriction also
  returns the listed items' children (attachments/notes have no
  `citation-key`). Hence the title-based join with per-item fallback. With
  Better BibTeX installed, `citation-key` is the BBT citekey.
  `item-create --from-csljson` accordingly ignores `id`/`citation-key`
  without listing them as unmapped, and passes `literal`/`raw` CSL dates
  through as Zotero free-form dates.
- **Better BibTeX.** Endpoints live on the main port (`/better-bibtex/cayw`
  with `?probe=true` for liveness, `/better-bibtex/json-rpc` for
  `item.export`). BBT's json-rpc `item.search` was observed failing with
  `ZoteroInvalidDataError` on BBT 9.0.63 × Zotero 10.0.1 — this skill does not
  use it; searching goes through the local API. `item.export` needs an open
  Zotero window (observed: with the window closed it failed with
  `-32603 … azp is null`); pinning is done
  by writing a `Citation Key: <key>` line into the item's Extra field.
  `/better-bibtex/export` answers 500 to naive GETs — use json-rpc.
  `cite` prefers the BBT citekey and BBT's export; if `item.export` is
  unavailable, it renames Zotero's exported entry to the resolved BBT key.
  Without BBT it uses Zotero's export key (`--no-bbt` forces this path),
  reporting `key_source` and `entry_source` separately. BBT availability
  does not authorize writes: `bbt-citekeys` reads by default, while `--pin`
  still requires explicit authorization and `--yes`.
- **Privacy.** `/items/<key>/file/view/url` and `/items/<key>/fulltext` can
  disclose local paths and document contents: a request to read, quote, or
  summarize a named attachment authorizes `/fulltext` for that task, whereas
  `/file/view/url` requires an explicit request for the local path.
  `annotations` reads the user's own highlight/note text — quote it only on
  request. The auth.json credential store is another secret: it is written
  0600/0700 and `status` flags looser modes.
- **Known but unused routes** (contract confirmed to exist, candidates for
  future work, not called by this skill): `/api/itemTypeFields?itemType=…`,
  `/api/itemTypeCreatorTypes?itemType=…`, `/api/users/0/items/trash`,
  `/api/users/0/items?format=keys|versions`, `/api/users/0/settings`
  (always `{}`), `/api/users/0/publications/items`, `/api/tags/<tag>`,
  saved-search CRUD (`POST/PUT/PATCH/DELETE /api/users/0/searches…`),
  library-wide `DELETE /api/users/0/tags?tag=a||b`, file upload
  (`POST …/items/<key>/file` + `POST /api/local/uploads/<uploadKey>`),
  batch fulltext (`POST /api/users/0/fulltext`, ≤10/req),
  `POST /connector/ping` (prefs JSON), `POST /connector/getTranslators`
  (~850 translators), `POST /connector/getTranslatorCode`,
  `POST /connector/installStyle`, `POST /connector/saveSnapshot`,
  `POST /connector/saveAttachment`, `POST /connector/saveSingleFile`,
  `POST /connector/saveStandaloneAttachment`,
  `POST /connector/getRecognizedItem`,
  `POST /connector/hasAttachmentResolvers`,
  `POST /connector/saveAttachmentFromResolver`,
  `POST /connector/getClientHostnames`, `POST /connector/proxies`,
  `POST /connector/delaySync`. Full request/response contracts for the
  connector family live in Zotero's server source
  (`chrome/content/zotero/xpcom/server/server_connector.js`); the
  integration endpoints (`/connector/document/execCommand`, `/respond`,
  `/integration/macWordCommand`) are stateful document RPC and deliberately
  out of scope.
- **Absent in Zotero 10.0.1** (404 when probed on that build — this skill
  neither calls nor implements them; re-probe on newer builds before relying
  on the absence):
  `/connector/sessionProgress`, `/connector/registerTranslators`,
  `/connector/citation`, `/connector/export`,
  `/connector/selectedTarget`, `/connector/targets`, `/exec/*`,
  `/annotation/*`, `/stream`.
