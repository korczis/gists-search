set positional-arguments

# Gist mirror -- catalogue generation and Meilisearch indexing.
# Connection settings come from the environment: MEILI_URL / MEILI_HTTP_ADDR,
# MEILI_MASTER_KEY, MEILI_INDEX (default "gists").

_default:
    @just --list

# --- catalogue ---------------------------------------------------------------

# Refresh gist metadata from the GitHub API into .cache/meta.jsonl
fetch-meta:
    ./tools/fetch_meta.sh

# Regenerate index.tsv and INDEX.md from cached metadata + working tree
index:
    ./tools/gen_index.py

# Fetch metadata and regenerate both catalogue files
catalogue: fetch-meta index

# --- meilisearch -------------------------------------------------------------

# Build the search feeds: enriched documents + section chunks
docs:
    ./tools/build_docs.py

# Push .cache/documents.ndjson into Meilisearch
import:
    ./tools/meili_import.py

# Full pipeline: metadata -> catalogue -> documents+chunks -> Meilisearch -> site data
reindex: fetch-meta index docs import site

# --- static site -------------------------------------------------------------

# Build the deployable payload: metadata for all gists, no file content
site:
    ./tools/build_site.py public

# Build the local-only payload: adds file content and chunk text (never deployed)
site-full:
    ./tools/build_site.py full

# Publish site/ to gh-pages (rebuilds the public payload; refuses any full payload)
deploy:
    #!/usr/bin/env bash
    set -euo pipefail
    ./tools/build_site.py public
    remote="$(git remote get-url origin)"
    staging="$(mktemp -d)"
    trap 'rm -rf "$staging"' EXIT
    rsync -a --exclude '*.full.json' site/ "$staging/"
    if compgen -G "$staging/data/*.full.json" > /dev/null; then
      echo "refusing to deploy: full payload present" >&2; exit 1
    fi
    touch "$staging/.nojekyll"
    git -C "$staging" init -q -b gh-pages
    git -C "$staging" add -A
    git -C "$staging" -c user.email="$(git config user.email)" \
        -c user.name="$(git config user.name)" \
        commit -qm "deploy site $(git rev-parse --short HEAD)"
    git -C "$staging" push -q -f "$remote" gh-pages
    echo "pushed gh-pages -> $remote"

# Query the index: just search "due diligence" -n 5 -f 'visibility = public'
search *ARGS:
    @./tools/search.py "$@"

# Serve site/ locally with the Meilisearch backend wired in, and open a browser
ui:
    @./tools/serve_ui.py

# Serve the UI without opening a browser (for an already-open tab)
ui-headless:
    @./tools/serve_ui.py --no-open

# Index health and document count
meili-status:
    @curl -s -H "Authorization: Bearer ${MEILI_MASTER_KEY:-}" \
      "${MEILI_URL:-http://${MEILI_HTTP_ADDR:-127.0.0.1:7700}}/indexes/${MEILI_INDEX:-gists}/stats" \
      | python3 -m json.tool

# Drop the Meilisearch index (documents only -- the mirror is untouched)
[confirm]
meili-drop:
    @curl -s -X DELETE -H "Authorization: Bearer ${MEILI_MASTER_KEY:-}" \
      "${MEILI_URL:-http://${MEILI_HTTP_ADDR:-127.0.0.1:7700}}/indexes/${MEILI_INDEX:-gists}"
    @echo "\nindex dropped"

# --- mirror maintenance ------------------------------------------------------

# Gists on GitHub with no local clone
drift:
    #!/usr/bin/env bash
    set -euo pipefail
    missing=0
    while IFS=$'\t' read -r id _; do
      if [ ! -d "$id" ]; then echo "missing $id"; missing=$((missing+1)); fi
    done < <(gh gist list --limit 2000)
    echo "$missing gist(s) not cloned"

# Clone every gist that is missing locally
clone-missing:
    #!/usr/bin/env bash
    set -euo pipefail
    while IFS=$'\t' read -r id _; do
      [ -d "$id" ] || { echo "cloning $id"; gh gist clone "$id" "$id"; }
    done < <(gh gist list --limit 2000)

# Fast-forward every clone (network-bound, ~965 repos)
pull:
    #!/usr/bin/env bash
    for d in */; do
      [ -d "$d/.git" ] || continue
      git -C "$d" pull --ff-only -q 2>/dev/null || echo "FAILED $d"
    done
    echo "pull sweep complete"

# Report any clone with a dirty working tree (this mirror should stay clean)
dirty:
    #!/usr/bin/env bash
    found=0
    for d in */; do
      [ -d "$d/.git" ] || continue
      if [ -n "$(git -C "$d" status --porcelain)" ]; then echo "dirty $d"; found=1; fi
    done
    [ "$found" -eq 0 ] && echo "all clones clean"

# Corpus size, visibility split, extension histogram
stats:
    #!/usr/bin/env bash
    shopt -s extglob
    dirs=( +([0-9a-f])/ )
    echo "gists:      ${#dirs[@]}"
    echo "files:      $(find "${dirs[@]}" -maxdepth 1 -type f | wc -l | tr -d ' ')"
    echo "disk:       $(du -sk "${dirs[@]}" | awk '{s+=$1} END {printf "%.0f MB\n", s/1024}')"
    echo "visibility: $(cut -f2 index.tsv | sort | uniq -c | tr '\n' ' ')"
    echo "no description: $(awk -F'\t' '$3==""' index.tsv | wc -l | tr -d ' ')"
    echo "top extensions:"
    find "${dirs[@]}" -maxdepth 1 -type f | sed 's/.*\.//' | sort | uniq -c | sort -rn | head -10
