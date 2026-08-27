# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this directory is

`~/dev/gists` is a **local mirror of every GitHub gist owned by `korczis`** — 965 gists, one
subdirectory per gist, each an independent git clone — plus a small toolchain that catalogues the
mirror and indexes it into Meilisearch for full-text search. The directory itself is **not** a git
repository and has no parent project; it is a corpus with a search pipeline bolted on.

- 965 clones · 92 public · 873 secret · ~190 MB on disk · 2 771 content files
- Content spans **2011 → 2026**; the mirror is verified complete against the API (0 gists missing).
- Mostly prose — Markdown notes, analyses, due-diligence write-ups, LLM transcripts, a large share
  in **Czech** — plus scattered code snippets, configs, logs and data dumps.

Treat it as a **document collection to search and index**, not as a codebase to build.

## Layout

```
gists/
├── justfile                  # entry point for every operation here
├── .envrc / .envrc.local     # direnv; secrets live in .local (0600, never committed)
├── tools/                    # the pipeline (see below)
│   └── ui/index.html         #   local search UI, served with the key injected
├── index.tsv                 # machine-readable catalogue (generated)
├── INDEX.md                  # human-readable catalogue (generated)
├── .cache/                   # generated, disposable
│   ├── meta.jsonl            #   GitHub API metadata, 965 records
│   └── documents.ndjson      #   Meilisearch feed, 2 771 docs, ~26 MB of text
└── <gist-id>/                # 965 of these, each a full git clone
    └── <files…>              # always flat — gists cannot contain subdirectories
```

Invariants the tooling relies on (all verified):

- **Every** gist subdirectory is a git clone with `origin git@gist.github.com:<id>.git`, branch
  `master`. Directory name **is** the gist ID.
- **No nesting.** Gists are flat, so one `os.listdir` level reaches every content file.
- Three ID shapes coexist: 7–8 char legacy numeric (43), 20-char hex (266), 32-char hex (656).
  `common.ID_RE` (`^[0-9a-f]{7,32}$` + a `.git` check) is what distinguishes a gist clone from
  `tools/` — anything iterating `*/` must apply the same filter or it will count `tools` as a gist.
- **676 of 965 gists have no description**, and non-empty ones repeat (`Test gist` ×5,
  `Nabla Infinity` ×2). Never key on description — the identity is `gist_id`, or
  `gist_id + filename` per file.
- All working trees are **clean**. Keep them that way — this is a mirror, not a workspace.

## Commands

`just` is the entry point; `just --list` shows everything.

```bash
just reindex          # full pipeline: API metadata → catalogue → documents → Meilisearch
just catalogue        # metadata + index.tsv/INDEX.md only
just search "query"   # query the index (accepts -n, -f, -s, --json)
just stats            # corpus size, visibility split, extension histogram
just drift            # gists on GitHub with no local clone
just clone-missing    # clone whatever drift reports
just pull             # fast-forward all 965 clones (slow, network-bound)
just dirty            # assert no clone has local modifications
just meili-status     # document count and index size
just meili-drop       # [confirm] drop the index; the mirror is untouched
just ui               # serve the search UI on :7790 and open a browser
just ui-headless      # same, without opening a browser
```

Individual stages, if you need them without the pipeline:

```bash
./tools/fetch_meta.sh     # → .cache/meta.jsonl
./tools/gen_index.py      # → index.tsv, INDEX.md
./tools/build_docs.py     # → .cache/documents.ndjson
./tools/meili_import.py   # → Meilisearch index
./tools/serve_ui.py       # → http://127.0.0.1:7790/
```

Grep-style search still works and is often faster for exact strings (`rg` skips `.git`):

```bash
rg -l 'pattern' | cut -d/ -f1 | sort -u   # → gist IDs, join against index.tsv
grep -iP '\tpattern' index.tsv             # metadata-only lookup by description
```

### Rules for this tree

- **Do not commit or push inside a gist clone** unless explicitly asked — a push publishes to
  GitHub, and 873 of these are secret gists.
- Put new tooling at the top level (`tools/`), **never** inside a `<gist-id>/` directory; anything
  written there becomes untracked noise in a real clone.
- `index.tsv`, `INDEX.md` and everything in `.cache/` are **generated — edit the scripts, not the
  output.** `.cache/` is disposable; `just reindex` rebuilds it.

## The toolchain (`tools/`)

| File | Role |
|------|------|
| `common.py` | Shared helpers: clone discovery, metadata loading, whitespace cleaning, ISO→epoch. Everything else imports it. |
| `fetch_meta.sh` | `gh api /gists --paginate` in **one** sweep → `.cache/meta.jsonl`. The API is the only source of `created_at`/`updated_at`/`public`. |
| `gen_index.py` | Rebuilds `index.tsv` + `INDEX.md` from cached metadata joined with the actual working tree. |
| `build_docs.py` | Walks the clones, emits one NDJSON document **per file**. |
| `meili_import.py` | Creates the index, applies settings, uploads NDJSON in byte-bounded batches, awaits every task. |
| `search.py` | Query CLI with cropping, highlighting, filters and sort. |
| `serve_ui.py` | Threaded local server that injects `MEILI_URL` / `MEILI_INDEX` / `MEILI_SEARCH_KEY` into `ui/index.html` at request time. |
| `ui/index.html` | Search-as-you-type UI: facet filters, sort, highlighted crops, click-to-copy local paths. Placeholders only — it holds no credential on disk. |

Notes that matter when changing them:

- `gen_index.py` output is deterministic: described gists first, case-insensitively by description;
  undescribed gists after, most recently updated first. Missing descriptions render as
  `_(no description)_`. Descriptions are whitespace-collapsed and `|` is escaped for the Markdown
  table. Files are written **LF** — the previous hand-made `index.tsv` was CRLF and carried
  CSV-style doubled quotes; both artefacts are gone.
- Metadata (timestamps, visibility) comes from the API cache, but the **file list comes from disk**,
  so the catalogue describes what is actually cloned rather than what GitHub reports.

## Environment and secrets

`direnv` loads `.envrc`, which sets non-secret defaults (`MEILI_URL`, `MEILI_INDEX`,
`GISTS_UI_PORT`) and sources **`.envrc.local`** — mode `0600`, holding `MEILI_MASTER_KEY` and
`MEILI_SEARCH_KEY`. Run `direnv allow` once after cloning or editing `.envrc`.

- `MEILI_MASTER_KEY` is for the importer only (write access). It must never reach a browser page,
  a committed file, or a log line.
- `MEILI_SEARCH_KEY` is Meilisearch's search-only key and is the one injected into the UI, which is
  why the UI is safe to open. `serve_ui.py` refuses to start without it and never falls back to the
  master key.

## Local search UI

`just ui` serves `tools/ui/index.html` on **http://127.0.0.1:7790/** (`GISTS_UI_PORT`) and opens a
browser. The page talks to Meilisearch directly — Meilisearch answers with
`access-control-allow-origin: *`, so no proxy is needed.

Features: search-as-you-type (120 ms debounce), visibility chips, extension facet built from
`facetDistribution`, sort by relevance/newest/oldest/largest, an "indexed body only" toggle that
filters out the 13 metadata-only documents, highlighted content crops, `/` to focus and `Esc` to
clear, and click-to-copy of the `gist_id/filename` local path.

Two things to know:

- Port **7701 is already taken** by another Meilisearch (v1.10.3, index `evidence`) on this
  machine — hence 7790.
- Highlighting uses private-use sentinels `\uE000` / `\uE001` rather than `<em>`: the response is
  HTML-escaped first and only then converted to `<mark>`, so gist content cannot inject markup.

## Meilisearch index

Live and populated: **2 771 documents** in index `gists` on the local instance.

Connection is read from the environment — `MEILI_URL` (or `MEILI_HTTP_ADDR`), `MEILI_MASTER_KEY`,
`MEILI_INDEX` (default `gists`). **The master key must never be written into a file here.**

**Document = one file**, not one gist: a single gist holds up to 115 unrelated files
(`8a974e3ac7111c8365ec36ade03afe3c`), so per-gist documents would destroy precision.

```
id           <gist_id>__<filename>, non-[A-Za-z0-9_-] replaced with _,
             suffixed -2, -3 … on collision (Meilisearch primary-key charset)
gist_id, filename, extension, description, visibility, url
created_at / updated_at   unix seconds (sortable) + *_iso strings (display)
size, n_files, has_content, skip_reason, content
```

Settings applied by `meili_import.py`:

- `searchableAttributes: [description, filename, content]` — order is priority, so a description
  hit outranks a filename hit outranks body text.
- `filterableAttributes: [visibility, extension, gist_id, has_content, created_at, updated_at, size]`
- `sortableAttributes: [updated_at, created_at, size]`
- `stopWords: []` — deliberately empty. The corpus is mixed Czech/English; either language's stop
  list would silently drop terms from the other half. Meilisearch's default normalisation already
  folds diacritics (`muchomurka` finds `Muchomůrka`).

**13 files carry metadata but no content** (`has_content = false`): 9 over the 1 MB cap
(`faf25…/*.topo.json` up to 7.0 MB, `491565…/log.txt` 3.6 MB, `11129552/yelp-better-listing.json`,
`43e582…/log-2zeros.txt`, `375c02…/result.json`) and 4 binaries (two PNGs, a GIF). They remain
findable by filename and description — raise `MAX_CONTENT_BYTES` in `build_docs.py` to pull them in.

Re-running `just reindex` is idempotent: documents are upserted on `id`, so renamed or deleted files
leave stale documents behind. Use `just meili-drop && just reindex` for a clean rebuild.
