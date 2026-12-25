# research-skills

Agent skills for evidence-grounded research and academic writing: gated assignment workflows, rapid literature reviews, independent evidence auditing, parallel multi-agent research, and local Zotero library management.

## Skills

| Skill | Use it for |
|---|---|
| `academic-writing` | Gated stage pipeline (`brief` → `plan` → `draft` → `check` → `review` → `feedback`) with append-only hash-bound logging (`wlog.py`), LaTeX build templates, and PDF clean-text extraction. |
| `evidence-review` | Auditing evidence-backed claims, verifying citation chains against primary sources, adjudicating independent reviewer panels, and running exposure-controlled staged synthesis. |
| `literature-cli` | Searching scholarly databases, resolving DOIs/citations, fetching lawful full-text PDFs (public/OA first, then the user's own authenticated session through a small institutional adapter plugin), and managing per-project `literature.sqlite` stores. |
| `literature-review` | Rapid literature reviews: PICO/SPIDER framing, screening with explicit roles (`anchor`/`support`/`counter`/`context`), full-text acquisition ladders, GRADE-style appraisal, and thematic synthesis. |
| `open-swarm` | Bounded, harness-agnostic parallel multi-agent research with an explicit fan-out gate, immutable worker evidence artifacts, frozen evidence pack, independent review, and structural validation (`check.py`). |
| `zotero` | Local Zotero Desktop CLI (`zotero.py`) via Zotero's local API and connector: library search, Better BibTeX citekey resolution/pinning, PDF annotations, full-text indexing, structured writes, and web/file imports. |

## Install

### Claude Code / Claude Plugin

```bash
claude plugin marketplace add Lutra-Fs/research-skills
claude plugin install research-skills@lutra-research
```

### Magpie

```bash
magpie library plugin import Lutra-Fs/research-skills
```

### Other Agent Skills clients

Copy or symlink any skill directory under `skills/` into your client's skills folder (for example `~/.agents/skills/` or `~/.claude/skills/`), or install via the Agent Skills CLI:

```bash
npx skills add Lutra-Fs/research-skills
```

## Personal and optional local files

The skills work out of the box with generic defaults and read optional user-owned files outside this repository when present:

- **Personal writing style (`_writing_style.md`)**: `academic-writing` defaults to the plain academic prose profile in `skills/academic-writing/references/style.md`. Place a `_writing_style.md` file in your assignment workspace or parent folder (or keep style preferences in agent memory) to layer personal voice preferences on top of the default.
- **Local APA 7th Edition Publication Manual PDF**: Not bundled for copyright reasons. If you own a local PDF copy, point to it in your workspace `AGENTS.md`, memory/notes, or the `$APA7_MANUAL_PDF` environment variable; `academic-writing` will look up uncertain citation rules via PDF bookmarks and cite exact section numbers.

## License

MIT — see [LICENSE](LICENSE).
