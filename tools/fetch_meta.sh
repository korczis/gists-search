#!/usr/bin/env bash
# Fetch authoritative gist metadata from the GitHub API into .cache/meta.jsonl.
# One request sweep (paginated) instead of 965 individual calls.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$ROOT/.cache/meta.jsonl"
mkdir -p "$ROOT/.cache"

gh api /gists --paginate \
  --jq '.[] | {id, description, public, created_at, updated_at, files: (.files|keys)}' \
  > "$OUT.tmp"

mv "$OUT.tmp" "$OUT"
echo "$(wc -l < "$OUT" | tr -d ' ') gists -> $OUT"
