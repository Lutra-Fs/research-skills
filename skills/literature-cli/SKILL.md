---
name: literature-cli
description: "Search scholarly databases, resolve DOIs/citations, fetch lawful full-text PDFs, and manage project literature.sqlite via the literature CLI (找论文, 找全文)."
license: MIT
---

# Literature CLI

Three operations on `<project>/literature.sqlite`: **search** scholarly providers into records, **fetch** lawful full text as validated files, and track **state** (records, selection, history, files). Relevance judgment and synthesis belong to `/literature-review`.

## Requirements language

In this skill and its references, `MUST`, `MUST NOT`, `SHOULD`, `SHOULD NOT`, and `MAY` carry their BCP 14 meanings ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) only when capitalized. Ordinary workflow steps use plain English. Machine-parsed formats use ABNF ([RFC 5234](https://www.rfc-editor.org/rfc/rfc5234)) with `%s` for case-sensitive literals ([RFC 7405](https://www.rfc-editor.org/rfc/rfc7405)); a rule left undefined in a grammar is free text understood by its name (JSON values follow [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259)).

## Quick start

Resolve `<SKILL_ROOT>` to this skill's absolute directory before running commands.

```bash
lit() { uv run "<SKILL_ROOT>/scripts/literature/cli.py" "$@"; }   # PEP 723 metadata provisions requests + pypdf
lit doctor
mkdir -p "<PROJECT>" && lit search "teacher workload" --source oa,eric --limit 20 --project "<PROJECT>"
lit show --project "<PROJECT>"            # paginated: inspect page.total, use --limit/--offset/--selected
lit select <ID> [<ID>...] --reason "<role>: <scope>" --project "<PROJECT>"
lit acquire --selected --project "<PROJECT>"
lit files --selected --project "<PROJECT>"
```

Other subcommands (`exclude`, `resolve`, `validate`, `attach`, `details`, `similar`, `history`, `import`, `export`, `access`, `sources`) and exit codes are specified in [`references/schema.md`](references/schema.md).

## Operating rules

- **Runtime:** `cli.py` carries PEP 723 inline metadata (`requires-python = ">=3.11"`, `requests>=2.32,<3`, `pypdf>=6,<8`), so `uv run` provisions a matching interpreter with both packages before each invocation and nothing needs a manual install. `python3 "<SKILL_ROOT>/scripts/literature/cli.py"` inside an activated virtual environment works the same way once `scripts/literature/requirements.txt` (the same two pins; a unit test keeps them in sync) is installed. `lit doctor` probes the interpreter and each package dynamically and exits `4` with one `dependency_missing` error per problem, each naming the `uv run` or `requirements.txt` remedy.
- **Project directory:** Create `<PROJECT>` before passing `--project <PROJECT>`. Every project command requires `--project`; `search` without `--project` runs statelessly (as do `doctor`, `sources`, `details`, and `validate --file`).
- **Single writer:** Run mutating commands sequentially (`select` and `acquire` accept multiple IDs in one call); a concurrent writer exits `75` (`lock_busy`).
- **Workspace isolation:** You MUST keep project databases, PDFs, and notes inside `<PROJECT>` and MUST NOT write them into `<SKILL_ROOT>`, because the skill directory is shared and version-controlled.
- **Provider outcomes:** Pick providers per discipline ([`references/providers.md`](references/providers.md)). Inspect per-provider status in `search.data.providers` before interpreting sparse hits, and state whether any shortlist ranked on metadata, abstract, or full text.
- **Full-text verification:** `acquire` reports per-record `full_text` status (`available`, `unverified`, `invalid`, `missing`) and a next step; verify presence from files on disk (`files --selected`) because `partial_failure` (exit `1`) can still leave every needed file on disk. The CLI validates and registers PDFs only; lawful non-PDF full text (such as Europe PMC XML or OA HTML) still counts as full-text reading outside `attach`. Details in [`references/fulltext.md`](references/fulltext.md).
- **Access boundaries:** You MUST retrieve full text only through lawful public endpoints or the user's own authenticated session ([`references/institutional-access.md`](references/institutional-access.md)), and MUST NOT bypass DRM/access controls or enter user credentials directly outside an authorized login skill (for example, delegating sign-in to the login skill named by the institutional adapter's `login_skill`, or asking the user to sign in). When no lawful copy is reachable, report the gap and ask the user for the PDF.
- **Institutional adapter:** Authenticated entry points (library landings, the OpenURL resolver, the redirector, ebook reader routes) come only from a Python `InstitutionalAdapter` plugin loaded from `LITERATURE_INSTITUTION_PLUGIN`, else `~/.config/literature-cli/adapter.py`; the CLI never imports Python from the project or working directory. With no adapter every institutional gate is closed (fail-closed) and `access` names both locations in `next_action`; a configured-but-broken plugin fails loud (`doctor` exits `1` with `invalid_institution_adapter`).

## Done when

- Every requested search, selection, or acquisition ran against `<PROJECT>/literature.sqlite` with provider errors and missing files reported verbatim from CLI JSON output.
- Every claimed full-text file is confirmed on disk via `files` or `validate`.

## Reference router

| Need | Read |
|---|---|
| Commands, SQLite tables, JSON envelope, exit codes, recovery | [`references/schema.md`](references/schema.md) |
| Resolve, acquire, validate, attach, `partial_failure` | [`references/fulltext.md`](references/fulltext.md) |
| Discipline routing, rate limits, API keys, Chinese scholarship | [`references/providers.md`](references/providers.md) |
| Last-resort institutional session fallback | [`references/institutional-access.md`](references/institutional-access.md) |
| `InstitutionalAdapter` plugin contract, resolution order and security boundary, resolver / redirector / Ebook Central recipes, in-browser PDF extraction | [`references/institutional-access.md`](references/institutional-access.md) |
