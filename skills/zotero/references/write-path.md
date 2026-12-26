# Write path — one-time authorization, then gated writes

Structured writes (create/update/delete items, collections, tags) go
through the Zotero 10+ local API and need a local API key. Obtain it once
per Zotero instance:

```bash
python3 "<SKILL_ROOT>/scripts/zotero.py" authorize
```

Resolve `<SKILL_ROOT>` to this skill's directory (every example below assumes it).

- **First run pops a dialog in the Zotero window**: tell the user to
  switch to Zotero and click "Allow" (or "Always Allow" to suppress
  future prompts). The command waits up to 120 s for the click.
- The key is stored in `~/.config/zotero-skill/auth.json` (directory
  0700, file 0600). Override the location with `--auth-file` (before or
  after the subcommand) or `$ZOTERO_SKILL_AUTH_FILE`.
- `status` reports the write-auth state: authorized / not authorized /
  credential-file permission problems / server-id mismatch.
- Every local-API write automatically sends the `Zotero-Server-ID` +
  `Zotero-API-Key` pair. On 401 (key invalid/revoked) or a server-id
  mismatch (412) the error tells the user to re-run `authorize`.
- The key has no per-library scope (it can write every writable library),
  and Zotero's settings can revoke it — keep the `--yes` discipline below.

Write commands (each prints the planned change first, then refuses with
exit code 1 unless `--yes` is passed; all of them also accept `--json`, in
which case the planned change stays on stderr above the error object and
stdout carries only the result payload):

| Command | One-line purpose |
|---|---|
| `item-create ( --fields JSON \| --from-csljson F ) [--type T] [--collection KEY] [--tags a,b] --yes` | Create one item; CSL JSON is mapped to Zotero fields (unmapped keys reported). |
| `item-update --item KEY --fields JSON --yes` | PATCH the given fields (fetches the current version first; `tags`/`collections` lists replace wholesale). |
| `item-delete --item KEY --yes` | Move the item to the Zotero trash — DELETE is always trash; no permanent-delete endpoint exists. |
| `collection-create --name NAME [--parent KEY] --yes` | Create a collection. |
| `collection-update --collection KEY [--name NAME] [--parent KEY \| --no-parent] --yes` | Rename and/or re-parent a collection. |
| `collection-delete --collection KEY --yes` | Delete a collection — it goes to the trash; items inside are kept. |
| `tag-delete --item KEY --tag NAME --yes` | Remove one tag from one item (PATCHes that item's tag list; the library-wide tag is untouched). |
| `set-fulltext --item ATTACHMENT_KEY ( --text-file F \| --text S ) [--pages N[/M]] --yes` | Overwrite an attachment's full-text index with external text (e.g. OCR from outside Zotero) so `q=` search covers it. `--item` is the attachment key `fulltext` reads; `--pages` sets indexedPages/totalPages. |

Before passing `--yes`, resolve the exact records, target collection, and
field values against the user's request or an applicable standing grant.
An already explicit authorization covers that operation; ask only for
missing details or a change outside its scope.

## Tests

`tests/test_zotero.py` is an offline `unittest` suite (fake HTTP server,
recorded subprocess calls, temporary directories — it never touches the
live Zotero app, a real `prefs.js`, or the real credential store):

```bash
python3 -B -m unittest discover -s "<SKILL_ROOT>/tests" -p "test_*.py"
```

Run it with `-B` so no `__pycache__` is left inside the skill directory.
