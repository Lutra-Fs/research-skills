# Better BibTeX — stable citekeys (optional plugin)

`status` reports whether Better BibTeX is available. `cite` prefers its
citekey and keeps the `.bib` entry consistent; without it, Zotero's export
key is used (`--no-bbt` forces that path). Output labels `key_source`.
`bbt-citekeys --item KEY` resolves keys read-only; `--pin --yes` writes
`Citation Key: <key>` into Extra and requires write authorization. A pin
that fails part-way keeps what succeeded: the JSON result lists `pinned`
and `failed` item keys (with the error), the command exits 1, and only the
failed items need a retry.

When diagnosing key resolution, BBT export failures, or pinning, read the
CSL JSON and Better BibTeX notes in
[references/local-api-notes.md](local-api-notes.md). Searches always go
through the local API — BBT's `item.search` has failed with
`ZoteroInvalidDataError` on the BBT 9 / Zotero 10 builds tried, so this skill
does not depend on it.
