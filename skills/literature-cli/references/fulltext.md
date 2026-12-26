# Full text: resolve, acquire, validate, attach

Resolve selected citations to lawful full-text files and record verifiable provenance in `<project>/literature.sqlite`. Public/OA retrieval runs first; authenticated institutional retrieval is a user-entitled fallback ([`institutional-access.md`](institutional-access.md)).

## Runtime and optional keys

Codebase: `<SKILL_ROOT>/scripts/literature/`. The script declares its own PEP 723 dependencies, so run it through uv (or with `python3` inside an activated virtual environment that has `scripts/literature/requirements.txt` installed). Check dependencies with:

```bash
lit() { uv run "<SKILL_ROOT>/scripts/literature/cli.py" "$@"; }
lit doctor
```

Local operations require no credentials (`doctor` reads no secrets). Optional provider keys are read lazily from the environment variables `OPENALEX_API_KEY_PASS_URI`, `SEMANTIC_SCHOLAR_API_KEY_PASS_URI` and `TROVE_API_KEY_PASS_URI` ([`providers.md`](providers.md)); inject them through whatever secret-manager wrapper launches the CLI, because the CLI itself never contacts a secret store. A value that is still an unresolved secret URI (such as a `pass://` locator) is reported as `credential_not_injected` — the warning names the problem, never the value — and the request continues anonymously. Anonymous public providers run without keys; Trove requires its key.

## Core commands

```bash
lit import --input reading-list.ris --project "<PROJECT>"
lit show --project "<PROJECT>"
lit resolve <RECORD_ID> --project "<PROJECT>"
lit acquire <RECORD_ID>|--selected|--all --project "<PROJECT>"
lit access <RECORD_ID> --project "<PROJECT>"
lit attach <RECORD_ID> --file paper.pdf --project "<PROJECT>"
lit history <RECORD_ID> --project "<PROJECT>"
```

## State and validation behavior

- **Storage:** `<project>/literature.sqlite` tracks records, selection, searches, files, and attempts; PDFs remain ordinary files under `<project>/papers/`. Stdout emits one JSON envelope (with captured provider warnings in `warnings`); raw `export` to stdout and `files --format paths` are the only non-envelope outputs.
- **Idempotent retries:** `acquire` retries unresolved records and skips verified `available` files. If a registered file's bytes changed on disk, `acquire` re-validates locally and preserves an unconfirmed replacement as `existing_unverified` (exit `3`) without downloading over it. Pass `--refresh` to acquire a separate copy while keeping existing local files; pass `--dry-run` for a zero-write preview.
- **Exact IDs:** Missing inputs or unmatched IDs exit `2` (error).
- **Legacy inputs:** Start new projects with `import` or `search --project`, and register existing verified PDFs with `attach`. Legacy JSONL/RIS files remain read-only exchange archives.
- **Public PDF acceptance:** Accept a public PDF only after signature (`%PDF`), EOF, parseability, integrity, and citation-identity checks pass. A `.pdf` URL suffix or MIME header alone is insufficient.
- **Trusted-source attachment:** For an entitled institutional file whose title, edition, and chapter span the agent verified, run:

  ```bash
  lit attach <ID> --file <PDF> --trusted-source <STABLE_HTTPS_URL> --reason "<EVIDENCE>" --project "<PROJECT>"
  ```

  This records `accepted_by=trusted_source` and `identity_status=not_checked` (caller attestation; structural and chapter-span checks still run). Preserve the exact requested printed-page range for chapters.

## Boundaries

- **Publication path:** You MUST register files through `attach` or `acquire` and MUST NOT hand-edit `literature.sqlite` or internal state files, because `attach` owns hashing, atomic publication, and recovery state.
- **Access and secrets:** You MUST retrieve full text only from lawful public endpoints or caller-supplied entitled URLs, and MUST NOT bypass paywalls/DRM, follow unsafe redirects, or persist credentials, cookies, session tokens, or signed URLs. Reuse an authenticated browser session or delegate sign-in to the optional owning login skill named by the institutional adapter plugin (`login_skill`, see [`institutional-access.md`](institutional-access.md)); you MUST NOT submit user credentials directly through this CLI.
- **Edition fidelity:** Keep `ambiguous_match`, `not_found`, and `institutional_required` outcomes visible; you MUST NOT silently substitute a different edition, because editions differ in pagination and content.
- **Scope:** This CLI handles citation retrieval and storage only; permanent course folder layout and course requirement judgments belong to an optional calling workflow (for example, a course-management skill).

## Next references

- [`schema.md`](schema.md) — JSON envelope, tables, exit codes, recovery mechanics.
- [`institutional-access.md`](institutional-access.md) — the `InstitutionalAdapter` plugin contract and resolution rules, and the authenticated retrieval protocol to run after `acquire` returns `institutional_required`, `authentication_required`, or `browser_required`.
