# Troubleshooting

| Symptom | Likely stage | Fix |
|---|---|---|
| `status=None detail=... connection refused` | Zotero not running | Start Zotero Desktop, re-check `status`. |
| `local_api_enabled_pref: false` | Local API disabled | `enable --restart` (quits Zotero, edits `prefs.js`, relaunches; the result's `api_ready` says whether the API came back). |
| `Zotero did not shut down within 8 s, so prefs.js was left untouched` | A running Zotero ignored the quit (Automation permission denied on macOS, slow shutdown) | Quit Zotero by hand, then re-run the same `enable/disable --restart`. |
| `restart` exits 1 with `api_ready: false` | Zotero launched but `/api/` never answered (local API pref off, slow start) | Check `status`; if the pref is off run `enable --restart`; otherwise retry `restart` once. |
| Pref true, API still down | Port 23119 closed / stale process | `restart`, then `status`. |
| `status` finds no prefs.js | Zotero never launched | Open Zotero once, then retry. |
| Read routes OK, connector errors | Connector server unavailable | Zotero must be fully running; check `probe` line `connector-ping`. |
| `No top-level Zotero items matched query` | No matches | Widen the query, or `inventory` to eyeball titles. |
| `Marker not found in <file>` | Stale draft | Confirm the marker string, re-run. |
| Import refused | Confirmation gate missing | Confirm records + target with the user, re-run with `--yes`. |
| `Write commands need a local API key` / 401 on a write | Not authorized, or key revoked in Zotero settings | Run `authorize` (click Allow in the Zotero dialog). |
| `Refusing to use the credential store: ... permissive` | auth.json modes too open | `chmod 600 ~/.config/zotero-skill/auth.json` and `chmod 700 ~/.config/zotero-skill`, or re-run `authorize`. |
| 412 on every write | Different Zotero instance than at authorize time | Re-run `authorize` against the current instance. |
| 412 on one PATCH | Item/collection changed concurrently | Re-run the command (it re-reads the version). |
| `authorize` → 429 | Dialog endpoint capped at 5/min | Wait ~60 s (Retry-After), retry. |
| Write command refused with "Planned change:" shown | Confirmation gate missing | Confirm the planned change with the user, re-run with `--yes`. With `--json` the block stays on stderr above the `command_failed` object. |
| `bbt-citekeys --pin` exits 1 with `failed: [...]` | Some items could not be PATCHed (401/412/5xx per item) | The JSON lists `pinned` and `failed`; fix the cause (re-`authorize`, re-read a changed item) and re-run for the failed keys only. |
| `Library BibTeX export hit the 500-page ceiling` | More than ~50 000 entries, or a server ignoring `start` | Export per collection or per item instead of `sync-bib`. |
| `web-save` verification `verified: false` | Save still in flight, local API disabled, incomplete/ambiguous read-back, or opaque target | Check the item in the Zotero UI; re-check with `search`. |
| `better-bibtex: not available` | BBT plugin missing/disabled (or Zotero closed) | Plugin is optional: `cite` falls back to Zotero export keys; re-check with `status`. |
| BBT warning `azp is null` / `-32603` from `item.export` | BBT json-rpc needs an open Zotero window | Open the Zotero window and retry; keys still resolve (csljson citation-key) and `cite` uses the renamed-entry fallback. |
| `annotations` prints 0 items | No PDF highlights/notes made yet (or filters too narrow) | Drop `--type`/`--tag`, try `--collection`, or confirm in the Zotero reader. |
| `search --saved ZZZZZZZZ` → 404 | No saved search with that key | Run `searches` for real keys; create saved searches in the Zotero UI. |
