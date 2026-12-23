# Better BibTeX — stable citekeys (optional plugin)

`status` reports whether Better BibTeX is available. `cite` prefers its
citekey and keeps the `.bib` entry consistent; without it, Zotero's export
key is used (`--no-bbt` forces that path). Output labels `key_source`.
`bbt-citekeys --item KEY` resolves keys read-only; `--pin --yes` writes
`Citation Key: <key>` into Extra and requires write authorization.

When diagnosing key resolution, BBT export failures, or pinning, read the
CSL JSON and Better BibTeX notes in
[references/local-api-notes.md](local-api-notes.md). Searches
always use the local API; BBT's `item.search` is broken on this installation.
