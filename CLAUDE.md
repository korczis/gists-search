# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`~/dev/gists` holds two things at once:

1. **A local mirror of every GitHub gist owned by `korczis`** — 965 gists, one subdirectory per
   gist, each an independent git clone. 2 771 files, ~2.4 M words, 2011 → 2026. Mostly prose (notes,
   analyses, due-diligence write-ups, LLM transcripts), roughly half Czech, plus code, configs, logs
   and data dumps.
2. **The `korczis/gists-search` repo** (`git@github.com:korczis/gists-search.git`, branch `main`) —
   the pipeline that catalogues, enriches, chunks and indexes that mirror. **The repo tracks only
   the tooling**; `.gitignore` excludes all 965 clone directories via `/*/` with `!/tools/`,
   `!/site/`, `!/docs/`.

Read `README.md` for the user-facing overview and `docs/architecture.md` for the pipeline design.
This file is the operating contract.

## The rule that shapes everything

**873 of the 965 gists are secret.** Anything published — GitHub Pages, a commit, an external
service — must carry metadata about documents, never the documents. The pipeline enforces this in
three places; do not weaken any of them:

- `build_site.py public` emits only the fields in `PUBLIC_FIELDS`. `full` mode adds content and
  writes to `*.full.json`, which `.gitignore` excludes.
- `just deploy` rebuilds the public payload, rsyncs with `--exclude '*.full.json'`, and aborts if a
  full payload is present anyway.
- `serve_ui.py` injects `MEILI_SEARCH_KEY` (search-only) into the page and refuses to fall back to
  the master key.

Deployed today at **https://korczis.github.io/gists-search/** (gh-pages branch, metadata only).

## Commands

```bash
just reindex          # whole pipeline: API → catalogue → docs+chunks → Meilisearch → site data
just ui               # serve site/ on :7790 with Meilisearch wired in, open a browser
just search "query"   # shell query (-n, -f, -s, --json)
just deploy           # publish site/ to gh-pages
just stats drift dirty pull clone-missing   # mirror maintenance
just meili-status / meili-drop              # index health / [confirm] drop
```

Stages individually: `tools/fetch_meta.sh`, `gen_index.py`, `build_docs.py`, `meili_import.py`,
`build_site.py [public|full]`, `serve_ui.py`, `search.py`.

`rg` is still the right tool for exact strings — it skips `.git` automatically:

```bash
rg -l 'pattern' | cut -d/ -f1 | sort -u   # → gist IDs, join against index.tsv
```

## Invariants

- Every gist subdirectory is a clone of `git@gist.github.com:<id>.git`, branch `master`. The
  directory name **is** the gist ID.
- **Gists are flat** — no nested directories, so one `os.listdir` level reaches every content file.
- Three ID shapes: 7–8 char legacy numeric (43), 20-char hex (266), 32-char hex (656).
  `common.ID_RE` (`^[0-9a-f]{7,32}$` plus a `.git` check) is what separates a clone from `tools/`.
  Anything iterating `*/` must apply the same filter or it counts `tools`, `site` and `docs` as gists.
- **676 gists have no description**, and non-empty ones repeat (`Test gist` ×5). Never key on
  description — identity is `gist_id`, or `gist_id + filename` per file.
- All working trees are clean; `just dirty` asserts it.
- **Never commit or push inside a gist clone** — a push publishes to GitHub.
- `index.tsv`, `INDEX.md`, `.cache/**` and `site/data/**` are generated. Edit the scripts.

## Pipeline shape

`meta.jsonl` (API: timestamps, visibility, description) is joined with the **file list from disk**,
so the catalogue reflects what is actually cloned.

`enrich.py` — deterministic, offline, ~3 s for the whole corpus. Per file: `kind`
(note/report/code/data/log/readme/config/transcript/markup/diff/other), `language`
(cs/en/mixed/unknown), `title`, `outline`, entities (IČO, link domains, e-mail domains, code
symbols), statistics (words, lines, reading minutes, headings, has_code, has_tables). E-mails are
reduced to domains on purpose.

`chunk.py` — 17 089 sections from 2 758 files. Prose splits at Markdown headings (code fences
respected), code at top-level definitions, logs/data into capped fixed windows. Then segments are
**merged** up to ~1 200 chars, oversized ones split at paragraph boundaries with 150 chars overlap,
and runts under 280 chars folded back. Merging matters as much as splitting.

Two Meilisearch indexes: `gists` (2 771 files, full text) and `gists_chunks` (17 089 sections).
`meili_import.py` drives both from the `FEEDS` table — add an index by adding an entry there.

**No stop-word list anywhere, deliberately** — the corpus is half Czech, half English, so either
list would silently drop the other's terms. Diacritics are folded by Meilisearch natively and by
MiniSearch's `processTerm` on the static path.

## Environment

`direnv` loads `.envrc` (non-secret defaults: `MEILI_URL`, `MEILI_INDEX`, `GISTS_UI_PORT=7790`) and
sources **`.envrc.local`** — mode `0600`, git-ignored, holding `MEILI_MASTER_KEY` (importer only)
and `MEILI_SEARCH_KEY` (the browser). Run `direnv allow` after cloning or editing `.envrc`.

Port **7701 is taken** by another Meilisearch on this machine (v1.10.3, index `evidence`) — hence
7790 for the UI.

## Site

`site/` is one page with two backends, differing only in `config.js`: the committed file selects the
static MiniSearch index; `serve_ui.py` generates a local one carrying the Meilisearch URL and search
key, which unlocks full text and the Files/Sections toggle. Tailwind 4 + Flowbite + MiniSearch are
**vendored** in `site/vendor/` — no CDN at runtime.

Highlighting uses private-use sentinels `U+E000` / `U+E001` instead of `<em>`: the payload is
HTML-escaped first, then converted to `<mark>`, so gist content cannot inject markup.

## Known gaps

- 13 files carry metadata but no content (`has_content = false`): 9 over the 1 MB cap in
  `build_docs.py`, 4 binaries. Raise `MAX_CONTENT_BYTES` to pull them in.
- Classification is heuristic. An LLM pass would attach as extra fields on `documents.ndjson`
  without touching the rest of the pipeline.
- Re-running `just reindex` upserts on `id`, so renamed or deleted files leave stale documents.
  `just meili-drop && just reindex` for a clean rebuild.
