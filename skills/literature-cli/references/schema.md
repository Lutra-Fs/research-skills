# Shared literature CLI and project contract

Run through uv, which provisions the PEP 723 dependencies declared in the script itself; `python3 "<SKILL_ROOT>/scripts/literature/cli.py"` inside an activated virtual environment with `scripts/literature/requirements.txt` installed is equivalent. Run `lit --help` for exact flags.

```bash
lit() { uv run "<SKILL_ROOT>/scripts/literature/cli.py" "$@"; }
``` Both `literature-cli` and `literature-review` call this codebase. The `<PROJECT>` directory must exist before running project commands.

## Command surface

| Operation | Subcommand and key flags |
|---|---|
| Local preflight | `doctor`, `sources` |
| Search | `search QUERY --source oa,s2,cr,pm,eric,trove\|all --limit 10 [--project DIR]` |
| Import | `import --input FILE --project DIR` (RIS file, or JSON/JSONL file or `-` stdin) |
| Read / select | `show [ID…] [--selected]`, `select ID…\|--selected\|--all --reason TEXT`, `exclude ID…\|--selected\|--all --reason TEXT` |
| Near duplicates | `similar --threshold 0.88` (advisory `left_id`/`right_id` pairs; manual merge only) |
| Candidate lookup | `resolve ID…\|--selected\|--all [--timeout 30] --project DIR` |
| Full text | `acquire ID…\|--selected\|--all [--refresh] [--dry-run] [--timeout 30] --project DIR` |
| Browser handoff | `access ID [--page evidence.json] --project DIR` (evaluates evidence; no browser I/O) |
| Register file | `attach ID --file PDF [--trusted-source URL --reason TEXT] --project DIR` |
| Verify | `validate [ID…]` or `validate --file PDF (--citation JSON \| --integrity-only)` |
| File inventory | `files [ID…] [--selected] --limit 50 --offset 0 [--format paths]` |
| Audit trail | `history [ID…] --kind attempts\|searches\|hits [--search-id ID]` |
| Exchange | `export ID…\|--selected\|--all --to jsonl\|ris\|csv [--out NEW_FILE]` |
| Exact API record | `details <S2_ID\|DOI:10.…> [--timeout 30]` |

Global flags work before or after the subcommand. List commands (`show`, `files`, `history`, `similar`) accept `--limit` and `--offset`. Explicit IDs are exact; unknown IDs exit `2`. Generated IDs follow `rec-…`; imported IDs and legacy aliases are preserved. Treat filename, Blackboard asset ID, candidate hit ID, and publication ID as distinct namespaces.

## SQLite schema and state separation

`<PROJECT>/literature.sqlite` has five fact tables: `records` (citation + selection), `searches` (query + provider outcomes), `hits` (run/provider/record provenance), `files` (path/hash/acceptance evidence), and `attempts` (acquisition/attachment log). PDFs stay under `<PROJECT>/papers/`; imported legacy paths remain in place.

You MUST NOT edit `.literature.lock`, SQLite rollback journals, or `.literature-staging` directly, because doing so can corrupt locking or atomic recovery state.

Selection (`unselected`, `selected`, `excluded`), file availability (`available`, `unverified`, `invalid`, `missing`), and latest attempt outcome are independent dimensions:

- `available`: registered file exists and either matches its stored `sha256` or passes local integrity + citation-identity validation after modification (preserving valid local annotations).
- `unverified` / `invalid`: file exists on disk but fails verification. Prior `trusted_source` acceptance applies only to the original `sha256`; a replaced file at the same path requires fresh verification.
- Normal `acquire` exits `3` (`existing_unverified`) on present unusable files without touching the network; `--refresh` acquires into a separate copy.
- A failed later attempt leaves existing registered files and selection state intact.

## JSON envelope and exit codes

All commands except raw `export` (without `--out`) and `files --format paths` emit one JSON envelope on stdout (including non-zero exits):

```abnf
; RFC 8259 tokens: ws, string, value, array, object; RFC 5234 Core Rule: DQUOTE (%x22)
envelope  = "{" ws
            DQUOTE %s"schema_version" DQUOTE ws ":" ws "1" ws "," ws
            DQUOTE %s"command" DQUOTE ws ":" ws ( string / %s"null" ) ws "," ws
            DQUOTE %s"ok" DQUOTE ws ":" ws ( %s"true" / %s"false" ) ws "," ws
            DQUOTE %s"data" DQUOTE ws ":" ws value ws "," ws
            DQUOTE %s"errors" DQUOTE ws ":" ws array ws "," ws
            DQUOTE %s"exit_code" DQUOTE ws ":" ws exit-code
            [ ws "," ws DQUOTE %s"page" DQUOTE ws ":" ws object ]
            [ ws "," ws DQUOTE %s"warnings" DQUOTE ws ":" ws array ]
            ws "}"
exit-code = "0" / "1" / "2" / "3" / "4" / "75" / "130"
```

| Exit code | Meaning |
|---|---|
| `0` | Completed (including `access` when it produces the requested handoff; `data` states `needs_action`) |
| `1` | Failure or partial provider/acquisition failure, or a configured institutional adapter plugin that fails to load or validate (`invalid_institution_adapter`) |
| `2` | Invalid input or unknown ID |
| `3` | Integrity or schema block (including `existing_unverified`), or `database_error` (the SQLite detail is redacted) |
| `4` | Missing dependency or no automatic route found (`resolve`) |
| `75` | Project writer lock busy (`lock_busy`), or the SQLite file reports `database is locked` / `busy` |
| `130` | Interrupted |

Key payload fields:

- `show.data[]`: `id`, citation fields, `selection`, `selection_reason`, `full_text_status`, `latest_attempt`. Paginated via `page` (`returned`, `total`, `offset`, `next_offset`, `selected`); non-null `next_offset` indicates remaining rows (ordered by creation time, then `id`).
- `files.data[]`: `id`, `record_id`, `path`, `file_path`, `exists`, `sha256`, `size`, `accepted_by`, `validation`, `attempt_id`, `created_at`, plus live `availability`, `current_sha256`, `original_hash_matches`, and `current_validation` / `availability_error` when bytes changed. `files --selected` includes missing selected records with `availability: missing`.
- `acquire.data`: `total`, `available`, `missing`, `missing_ids`, `records[]` (`full_text`, `file_path`, `why`, `next`). `full_text` reflects files verified on disk; full attempt logs live in `history --kind attempts`.
- `search.data`: `providers`, `raw_hits`, `unique_records`, `search_id`, `records`. Provider errors remain visible alongside healthy sources; zero hits with healthy provider has status `success` and count `0`.
- `doctor.data`: `python` (`version`, `supported`), `requests.available` and `pypdf.available` (probed with `importlib.util.find_spec`, never assumed), `sqlite.version`, `credential_injection` (`mode: environment`, `optional: true`, `secrets_read: false`) and `institutional_adapter`. An unsupported interpreter or an unimportable package exits `4` with one `dependency_missing` error per problem, each naming the `uv run` / `requirements.txt` remedy.
- `doctor.data.institutional_adapter`: `configured`, `valid` (`null` when unconfigured), `id`, `label`, `source` (`environment` = `LITERATURE_INSTITUTION_PLUGIN`, `default_path` = `~/.config/literature-cli/adapter.py`, `null` when unconfigured), `path`, `login_skill`, `error`. A configured plugin that fails to load or validate exits `1` with the offending field in `error`.
- `sources.data.institutional`: one string; it names the loaded adapter or names the two configuration locations when none is loaded.
- `access.data`: `status` (`needs_action`), `entry_url`, `recorded_url` (the stable `https://doi.org/<DOI>` form), `candidate_urls`, `institutional_adapter` (`{configured: false}` or `{configured: true, id, login_skill}`), `next_action`, plus `page_url` and `candidates` when `--page` was supplied. Without an adapter `entry_url` and `recorded_url` are `null` and `candidate_urls` empty; a broken configured plugin exits `1`.
- `history --kind searches`: rows include `raw_hits` and `unique_records`.
- `--dry-run`: zero network, credential lookup, database write, or file publication; previews the local operation plan.

## Citation exchange

Standard fields: `id`/`request_id`, `title`, `authors`, `year`, `doi`, `isbn`, `item_type`, `container_title`, `chapter_number`, `edition`, `pages`, `candidate_urls`. Extra course/context fields are preserved after secret redaction.

- **RIS:** Recognizes `TY`, `TI/T1/CT`, `T2/BT`, `AU/A1`, `PY/Y1/DA`, `DO`, `SN`, `ET`, `SP/EP`, `UR/L1/L2`, `ID/AN` (`CHAP` → chapter); preserves native fields in `ris_fields` and exports chapter/selection/context in an `N1` `literature-context:` JSON note.
- **JSONL / CSV:** JSONL is the lossless primary exchange format; CSV serializes arrays/objects as JSON cells.
- **Export safety:** `export --out NEW_FILE` writes only to a new path and refuses to overwrite existing files; exports are point-in-time snapshots.

## PDF acceptance and atomic recovery

- **Public PDFs:** Require `%PDF` signature, EOF, clean parse, and document identity (front-page evidence bounded to page 1 in `pypdf` and Poppler; bibliography DOIs are excluded from main-document identity). Metadata, edition, range, and chapter checks remain enforced; OCR is manual.
- **Trusted-source attachments:** Require stable HTTPS URL + caller `--reason`; checks integrity and chapter span, records `identity_match=null`, `identity_status=not_checked`, `accepted_by=trusted_source`.
- **Atomic publication:** Attempts record validated temp path, target path, and `sha256` before publishing, preventing file clobber. Re-running `acquire` recovers prepared publications by exact path and hash without scanning `~/Downloads`. Network I/O runs outside SQLite transactions.
