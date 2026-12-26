# Web capture — HTML → detect → save

Capture a web page into Zotero via the connector (no local-API
authorization needed). Resolve `<SKILL_ROOT>` to this skill's directory:

```bash
python3 "<SKILL_ROOT>/scripts/zotero.py" web-detect --uri "https://example.com/paper" --html-file page.html
python3 "<SKILL_ROOT>/scripts/zotero.py" web-save --uri "https://example.com/paper" --html-file page.html \
    --collection "Reading List" --tags to-read --yes
```

Both commands take `--json`: the planned change and any `[warning]` notes
stay on stderr, stdout holds only the payload.

- `web-detect` is read-only: it posts `{uri, html}` to
  `/connector/detect` and lists the translators that match the page.
- `web-save` runs
  detect → `POST /connector/saveItems` → optional
  `POST /connector/updateSession` (retargets to `--collection`, applies
  `--tags`) → verifies every item through the local API against a pre-save
  key baseline, title, supplied URL/tags, and a collection key when exposed.
  You MUST NOT treat an older same-title item as proof of this save
  (pre-existing items do not confirm a new write). The connector has
  **no** `sessionProgress` endpoint in Zotero 10.
- Without `--items`/`--items-file` (connector-format items JSON) it
  synthesizes a `webpage` item from the page `<title>` — check
  `web-detect` first to see whether a real translator exists. Because
  verification matches on title, an `--items` entry with a missing or blank
  `title` is refused before anything is saved.
- `--collection` accepts a connector target id (e.g. `C23`), an exact
  collection name, or a collection key when the targets tree exposes one;
  `selected-target` shows the ids. Ambiguous names/keys refuse before saving;
  choose a stable target id. Saves otherwise use the UI's selected target.
- Results distinguish `accepted` from `saved`: `status=completed` requires
  all item read-backs and any target/tag update to succeed. Failed session
  updates are `partial`; unavailable/ambiguous read-back or an opaque target
  without a verifiable library/collection identifier is `unknown`. Both exit 1
  (with `--json`: a `partial_result` error object on stderr after the
  command's `[warning]` lines, the payload on stdout), retain the session and
  per-item evidence, and set `retry_safe:false`. Inspect
  existing items in Zotero before any recovery; you MUST NOT re-import an
  accepted save (re-running can duplicate items in Zotero).
- Candidate searches paginate at 100 items with a 20-page ceiling. Missing
  pages, overlapping IDs, or a changing snapshot cannot prove a new save.
  `target_applied:true` requires per-item membership read-back; otherwise it
  is `null`. A failed update response is recorded separately while leaving
  target application unconfirmed. A lost/non-success save response reports
  `status=unknown`, `accepted:null`, and `retry_safe:false`.
