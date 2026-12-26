---
name: zotero
description: "Search, export, cite, and maintain a local Zotero Desktop library via its local API and connector: items, collections, Better BibTeX citekeys, PDF annotations, full-text indexing, and web/file imports."
license: MIT
metadata:
  version: "0.4.0"
---

# Zotero Local Library

Single-entry Python 3 stdlib CLI for Zotero Desktop's local services on `http://127.0.0.1:23119` (reads via `/api/users/0`, structured writes after one-time `authorize` on Zotero 10+, web capture/imports via `/connector/*`):

```bash
python3 "<SKILL_ROOT>/scripts/zotero.py" <command> [...]
```

Resolve `<SKILL_ROOT>` to this skill's directory; rely on the CLI for port, prefs, and profile discovery.

## Requirements language

`MUST`, `MUST NOT`, `SHOULD`, and `MAY` carry BCP 14 meanings ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) only when capitalized. Machine-parsed output is JSON ([RFC 8259](https://www.rfc-editor.org/rfc/rfc8259)); examples show the exact shape.

## Session preflight

1. Confirm Zotero Desktop has been launched at least once and check readiness:
   ```bash
   python3 "<SKILL_ROOT>/scripts/zotero.py" status --json
   ```
2. If `local_api_enabled_pref` is `false` and the user requested Zotero work:
   ```bash
   python3 "<SKILL_ROOT>/scripts/zotero.py" enable --restart
   ```
   (`enable`/`disable` back up `prefs.js` with a timestamp before editing and are no-ops — no rewrite, no backup — when the pref already has the requested value. With `--restart` they quit Zotero first and wait up to 8 s for it to shut down (a running Zotero flushes `prefs.js` on exit), rewrite the file, relaunch, and then poll the API for up to ~45 s; Zotero is typically ready within a few seconds. The JSON result reports `changed`, `restarted`, and `api_ready` separately — check `api_ready` before trusting the restart.)
3. Structured CRUD writes require a one-time `authorize` ([`references/write-path.md`](references/write-path.md)); web capture (`web-detect` / `web-save`) and connector imports require no `authorize`.

## Attachment privacy boundary

- A request to read, quote, or summarize a named attachment authorizes calling `fulltext <attachment_key>` for that task.
- Call `file-url <attachment_key>` only when the user explicitly asks for the local file path.
- Keep unrelated attachment text and local paths out of responses; clarify ambiguous attachment identity with the user.

## Command reference

Every subcommand accepts `--json` (write commands included, so a gated run fails with a JSON error instead of a usage error); `inventory` and `search` support `--limit N` and `--start N`.

| Category | Commands |
|---|---|
| Readiness | `status`, `enable [--restart]`, `disable [--restart]`, `restart`, `probe` |
| Read-only | `inventory [--include-children]`, `collections`, `tags`, `groups`, `searches`, `search <query>\|--saved KEY [--with-bibtex-keys]`, `children <item_key>`, `annotations [--item KEY\|--collection KEY] [--type T] [--tag T] [--limit N]`, `fulltext <att_key> [--out F]`, `file-url <att_key>` |
| Export & cite | `export-bibtex [--item-key KEY] [--include-children] [--out F]`, `export-csljson [--collection KEY] [--limit N] [--out F]`, `sync-bib [--out references.bib] [--include-children]`, `citations [--style apa]`, `cite (--item-key KEY\|--query TEXT) (--tex F\|--markdown F) [--bib references.bib] [--marker S] [--no-bbt]`, `bbt-citekeys --item KEY… [--pin --yes]` |
| Connector | `selected-target`, `import-bibtex (--file F\|--text S) [--session ID] --yes`, `import-ris (--file F\|--text S) [--session ID] --yes`, `web-detect --uri URL (--html-file F\|--html S) [--cookie S]`, `web-save --uri URL (--html-file F\|--html S) [--items JSON\|--items-file F] [--collection T] [--tags a,b] [--session ID] --yes` |
| Write (local API; `authorize` once) | `authorize [--app-name NAME]`, `item-create (--fields JSON\|--from-csljson F) [--type T] [--collection KEY] [--tags a,b] --yes`, `item-update --item KEY --fields JSON --yes`, `item-delete --item KEY --yes`, `collection-create --name NAME [--parent KEY] --yes`, `collection-update --collection KEY [--name NAME] [--parent KEY\|--no-parent] --yes`, `collection-delete --collection KEY --yes`, `tag-delete --item KEY --tag NAME --yes`, `set-fulltext --item ATT_KEY (--text-file F\|--text S) [--pages N[/M]] --yes` |

### Common workflows

```bash
# Find -> read -> cite
python3 "<SKILL_ROOT>/scripts/zotero.py" status --json
python3 "<SKILL_ROOT>/scripts/zotero.py" search "attention is all you need" --with-bibtex-keys
python3 "<SKILL_ROOT>/scripts/zotero.py" children PXW99EKT
python3 "<SKILL_ROOT>/scripts/zotero.py" cite --query "attention is all you need" --markdown draft.md --bib references.bib

# Refresh .bib / render APA list
python3 "<SKILL_ROOT>/scripts/zotero.py" sync-bib --out paper/references.bib
python3 "<SKILL_ROOT>/scripts/zotero.py" citations --style apa --json
```

## Key separation

Keep both identifiers distinct and report both when citing:

- **Zotero item key** (8-char library ID, e.g. `PXW99EKT`): passed to `children`, `fulltext`, `export-bibtex --item-key`, `cite --item-key`, `bbt-citekeys --item`.
- **BibTeX / citation key** (e.g. `vaswani_attention_2023`): written into `.bib`, `\cite{...}`, and `[@...]`; resolved from Better BibTeX when running, else Zotero's export key (`key_source` reported by `cite` and `search --with-bibtex-keys`).

## Write gates

- **Authorization before `--yes`:** CRUD commands, `web-save`, `set-fulltext`, and `bbt-citekeys --pin` print their planned change and exit `1` without `--yes`; `import-bibtex` and `import-ris` also refuse with exit `1` without `--yes`. You MUST have user authorization covering the exact planned change before passing `--yes` so library mutations match user intent (reuse authorization already given in the user's request; ask when scope or target is missing).
- **Selected-target check:** `import-bibtex` / `import-ris` write into the currently selected Zotero UI library/collection. Check `selected-target` and confirm records + target unless the user already specified both.
- **Recoverability:** Item/collection deletes move to Zotero Trash; `tag-delete` removes only that tag from the named item; `set-fulltext` replaces only Zotero's rebuildable search index for one attachment (leaves the underlying file intact). `authorize` uses Zotero's own Allow dialog as consent.
- **`cite` safety:** Validates `--marker` (replaces first occurrence only) and distinct regular-file targets before modifying either `.bib` (idempotent per key) or draft.

## Output and error contract

- **Item lists / searches:** Report title, creators, year, Zotero item key, and BibTeX key (when available).
- **Exports / citations:** Report absolute output path + entry/item count (`bibtex_entries` / `entries` / `items`), or edited file, inserted citation, `.bib` path, and whether a new entry was added.
- **Blocked states:** Name the exact stage (Zotero not installed / local API disabled / port 23119 unreachable / connector unavailable / no match / write unconfirmed).
- **Error JSON on stderr (with `--json`):** every failure ends with one JSON object on stderr, for example
  ```json
  {"ok": false, "error": {"type": "command_failed", "message": "Refusing to create an item without confirmation: ..."}}
  ```
  `error.type` is `usage_error` (exit 2 — argparse rejected the line, the message quotes its reason), `command_failed` (exit 1 — the command stopped with an error and did nothing partial), or `partial_result` (exit 1 — part of the work was done and the command's own payload on stdout says what, e.g. `web-save` with an unverified save or `bbt-citekeys --pin` with `pinned`/`failed` lists). Prose the command printed first (`Planned change:` blocks, `[warning]` lines) stays on stderr above that JSON line; stdout is never mixed with errors.

## Reference router

| Need | Read |
|---|---|
| First structured write, `authorize`, item/collection/tag CRUD, `set-fulltext` | [`references/write-path.md`](references/write-path.md) |
| URL capture (`web-detect`, `web-save`) | [`references/web-capture.md`](references/web-capture.md) |
| Better BibTeX citekey pinning (`bbt-citekeys`) | [`references/better-bibtex.md`](references/better-bibtex.md) |
| Annotations, parent items, `set-fulltext`, reindexing | [`references/reading-loop.md`](references/reading-loop.md) |
| Failures or empty results | [`references/troubleshooting.md`](references/troubleshooting.md) |
| Raw local API endpoint details | [`references/local-api-notes.md`](references/local-api-notes.md) |

## Done when

Requested reads report title, creators, year, Zotero item key, and BibTeX key without leaking unauthorized attachment paths; requested writes ran with matching authorization, `--yes`, and verified read-back / output counts.
