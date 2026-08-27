# Architecture

## The problem

965 gists, 2 771 files, ~2.4 million words, accumulated 2011–2026. The directory names are opaque
hashes, 676 gists have no description at all, and roughly half the prose is Czech. Nothing about the
corpus is self-describing: `grep` finds strings, but not *what a document is*.

The pipeline exists to turn that into something you can ask questions of.

## Stages

```
                      gh api /gists --paginate
                                │
                                ▼
                      .cache/meta.jsonl          965 records: description,
                                │                visibility, created/updated
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       │
  index.tsv / INDEX.md   965 git clones ────────────────┤
   (catalogue)            (file contents)               │
                                │                       │
                                ▼                       │
                        enrich.py + chunk.py ◀──────────┘
                                │
                ┌───────────────┴────────────────┐
                ▼                                ▼
      .cache/documents.ndjson          .cache/chunks.ndjson
        2 771 files, enriched            17 089 sections
                │                                │
      ┌─────────┴──────────┐                     │
      ▼                    ▼                     ▼
site/data/docs.json   Meilisearch `gists`   Meilisearch `gists_chunks`
 metadata only,        full text,            section-level retrieval
 → GitHub Pages        local only            local only
```

Metadata always comes from the API; the **file list always comes from disk**, so the catalogue
describes what is actually cloned rather than what GitHub reports.

## Why two units

A whole file is the wrong retrieval unit. The corpus median is 3.3 k characters, but the p90 is
14 k and the largest indexed file is 921 k. One gist holds 115 unrelated files. Searching files
gives you a document; searching chunks gives you the paragraph.

Both are kept because they answer different questions:

- **Files** — "what documents exist about X", faceting, browsing, the corpus overview.
- **Chunks** — "where is X actually said", with the heading path as breadcrumb.

## Chunking rules

| Kind | Split at | Cap |
|------|----------|-----|
| `note`, `report`, `readme`, `transcript`, `markup` | Markdown headings, code fences respected | 80 chunks |
| `code`, `config`, `diff` | top-level definitions, else blank lines | 80 chunks |
| `log`, `data`, `other` | fixed 2 200-char windows | 20 chunks |

Then: consecutive segments are **merged** up to ~1 200 characters, oversized ones **split** at
paragraph boundaries with 150 characters of overlap, and runts under 280 characters are folded back
into their predecessor. Merging matters as much as splitting — a report with 69 headings would
otherwise become 69 stubs, none of which answers anything alone.

Result: 17 089 chunks from 2 758 files with content, median ~1 000 characters.

## Classification

`enrich.py` is deterministic and offline: the whole corpus takes about three seconds, which is what
makes it re-runnable on every build. It is heuristic, not perfect, and that is the trade — an LLM
pass over 2 771 documents costs real money and cannot run in a `just` recipe.

Distribution as of the last build:

```
note 1337  report 563  code 441  data 115  log 90  readme 82
config 46  transcript 45  other 35  markup 9  diff 8

cs 1260  en 1088  unknown 415  mixed 8
```

An LLM enrichment pass would plug in as an extra field on `documents.ndjson` — topic labels,
summaries, entity resolution — without touching the rest of the pipeline.

## The publication boundary

873 of the 965 gists are secret. That single fact shapes the deployment:

- `build_site.py public` emits **metadata only** — description, title, filename, kind, language,
  outline, statistics, link domains, IČO numbers. No file content, no chunk text.
- `build_site.py full` adds content and chunks, writes to `*.full.json`, which is git-ignored.
- `just deploy` rebuilds the public payload, `rsync --exclude '*.full.json'`, and **aborts** if a
  full payload is somehow present.
- The browser never receives a master key. `serve_ui.py` injects `MEILI_SEARCH_KEY` (search-only)
  and refuses to start without it.

## Search stack

| | Static | Meilisearch |
|---|---|---|
| Engine | MiniSearch 7.2 | Meilisearch 1.53 |
| Index built | in the browser, ~95 ms | server-side |
| Payload | 2.41 MB, 0.49 MB gzipped | ~26 MB of text |
| Diacritics | `processTerm` folds NFD | native normaliser |
| Stop words | none | none — deliberately |

No stop-word list is configured on either path. The corpus is half Czech and half English; either
language's list would silently drop the other's terms.

Highlighting uses private-use sentinels `U+E000` / `U+E001` rather than `<em>`: the response is
HTML-escaped first and only then converted to `<mark>`, so nothing in a gist can inject markup.
