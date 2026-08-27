# Gist Mirror

A local mirror of every GitHub gist owned by [`korczis`](https://github.com/korczis) — **965 gists,
2 771 files, ~2.4 million words, 2011 → 2026** — plus the pipeline that catalogues, analyses,
chunks and indexes it for search.

Most of the corpus is prose: notes, analyses, due-diligence write-ups and LLM transcripts, roughly
half in Czech and half in English, with code snippets, configs, logs and data dumps mixed in. It is
a document collection with a search pipeline, not an application.

**Live search:** the deployed site indexes *metadata only* — descriptions, titles, filenames and
heading outlines. **No file content is published**, because 873 of the 965 gists are secret. Full
text lives in the local Meilisearch mode.

---

## Quickstart

```bash
direnv allow          # loads .envrc; secrets come from .envrc.local
just reindex          # API metadata → catalogue → documents + chunks → Meilisearch → site data
just ui               # http://127.0.0.1:7790 — full-text search over everything
```

`just --list` shows all recipes.

| Recipe | What it does |
|--------|--------------|
| `just reindex` | The whole pipeline, end to end (~50 s) |
| `just catalogue` | Refresh `index.tsv` + `INDEX.md` only |
| `just docs` | Rebuild the document and chunk feeds |
| `just import` | Push both feeds into Meilisearch |
| `just site` | Build the deployable metadata payload |
| `just site-full` | Build the local payload *with* content (git-ignored) |
| `just ui` | Serve `site/` with the Meilisearch backend wired in |
| `just search "query"` | Query from the shell (`-n`, `-f`, `-s`, `--json`) |
| `just stats` / `just drift` / `just dirty` | Corpus stats, un-cloned gists, local modifications |
| `just pull` / `just clone-missing` | Maintain the mirror |
| `just deploy` | Publish `site/` to GitHub Pages |

## How a file becomes searchable

```
GitHub API ──▶ .cache/meta.jsonl ──┐
                                   ├─▶ index.tsv / INDEX.md   (catalogue)
965 git clones ────────────────────┤
                                   ├─▶ .cache/documents.ndjson  2 771 enriched files
                                   └─▶ .cache/chunks.ndjson    17 089 sections
                                            │
                          ┌─────────────────┴──────────────────┐
                          ▼                                    ▼
                  Meilisearch (local)                  site/data/docs.json
                  gists + gists_chunks                 MiniSearch, metadata only
                  full text, 2 indexes                 → GitHub Pages
```

**Enrichment** (`tools/enrich.py`) runs over every file and is deterministic and offline — the whole
corpus takes about three seconds:

- **kind** — `note`, `report`, `code`, `data`, `log`, `readme`, `config`, `transcript`, `markup`,
  `diff`, `other`. A transcript is detected from its speaker markers, a report from heading and
  table density.
- **language** — `cs` / `en` / `mixed` / `unknown`, from stop-word and diacritic ratios. The corpus
  really is half Czech (1 260 cs, 1 088 en), which is why no stop-word list is configured anywhere:
  either language's list would silently drop the other's terms.
- **title** — first H1, front-matter `title`, or first substantial line.
- **outline** — the heading sequence, searchable and shown as chips on each result.
- **entities** — IČO company numbers (41 files carry them), link domains, e-mail domains, and code
  symbols. E-mails are reduced to domains: the corpus is full of personal addresses and a domain is
  enough to find the document again.
- **statistics** — words, lines, reading time, heading count, has-code, has-tables.

**Chunking** (`tools/chunk.py`) splits each file into retrievable sections, because a whole file is
the wrong unit: a 26-minute Czech report and a 40-line shell script both collapse to one hit with
one crop. Prose splits at Markdown headings (respecting code fences), code at top-level definitions,
logs and data into capped fixed windows. Segments are then *merged* up to ~1 200 characters — a
report with 69 headings would otherwise become 69 stubs — and oversized ones split at paragraph
boundaries with overlap. Each chunk keeps its heading path, so a hit tells you where in the document
you landed.

## Search modes

|  | Static (deployed) | Meilisearch (local) |
|---|---|---|
| Engine | MiniSearch, index built in the browser (~95 ms) | Meilisearch 1.53 |
| Corpus | 2 771 metadata records, 0.49 MB gzipped | 2 771 files + 17 089 chunks |
| Searches | title, description, filename, outline | everything, including full body text |
| Modes | Files | Files **and** Sections |
| Czech | diacritics folded at index and query time | folded by Meilisearch's normaliser |

The page is the same in both cases. Only `config.js` differs: the committed one selects the static
index; `tools/serve_ui.py` generates a local one carrying the Meilisearch URL and a **search-only**
key. It refuses to start with only a master key — the page runs in a browser and its source is
readable.

## Layout

```
justfile                 every operation
.envrc / .envrc.local    direnv; secrets in .local (0600, never committed)
index.tsv / INDEX.md     generated catalogue
tools/                   the pipeline
  common.py                clone discovery, metadata, helpers
  fetch_meta.sh            one paginated API sweep → .cache/meta.jsonl
  gen_index.py             → index.tsv, INDEX.md
  enrich.py                classification, language, title, outline, entities
  chunk.py                 section splitting
  build_docs.py            → documents.ndjson + chunks.ndjson
  build_site.py            → site/data/*.json  (public | full)
  meili_import.py          → Meilisearch, both indexes
  serve_ui.py              local server, injects the search key
  search.py                shell query CLI
site/                    the static app (Tailwind + Flowbite, MiniSearch)
<gist-id>/               965 git clones — ignored by this repo
```

## Notes on the mirror

Each `<gist-id>/` directory is an independent clone of `git@gist.github.com:<id>.git`. Gists are
flat, so there are no nested directories. **Do not commit or push inside one** — a push publishes to
GitHub, and most of them are secret. All working trees are expected to be clean; `just dirty`
asserts it.

`index.tsv`, `INDEX.md`, everything in `.cache/` and everything in `site/data/` is generated. Edit
the scripts, not the output.
