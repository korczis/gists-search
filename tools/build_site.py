#!/usr/bin/env python3
"""Build the static search payload for site/.

Two modes, and the difference is the whole point:

  public (default)  metadata for all 965 gists -- description, title, filename,
                    kind, language, outline, entities. NO file content. This is
                    what gets deployed, because 873 of the gists are secret.
  full              adds file content and chunk text. Local use only; the build
                    writes it to a path that is git-ignored and never deployed.

Usage: build_site.py [public|full]
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import CACHE, ROOT  # noqa: E402

SITE_DATA = os.path.join(ROOT, "site", "data")

# Metadata fields that are safe to publish: they describe the document, they are
# not the document. Content and chunk text are added only in full mode.
PUBLIC_FIELDS = [
    "id", "gist_id", "filename", "title", "description", "kind", "language",
    "extension", "visibility", "created_iso", "updated_iso", "size", "words",
    "reading_minutes", "n_files", "n_headings", "has_code", "has_tables",
    "has_content", "url", "outline", "ico", "domains",
]


def read(name):
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        raise SystemExit(f"missing {path} -- run tools/build_docs.py first")
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def facet_counts(documents, field):
    counts = {}
    for document in documents:
        counts[document[field]] = counts.get(document[field], 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def write(path, payload):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
    return os.path.getsize(path)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "public"
    if mode not in ("public", "full"):
        raise SystemExit("mode must be 'public' or 'full'")

    os.makedirs(SITE_DATA, exist_ok=True)
    documents = read("documents.ndjson")

    records = [{field: document[field] for field in PUBLIC_FIELDS} for document in documents]
    if mode == "full":
        for record, document in zip(records, documents):
            record["content"] = document["content"]

    gists = {}
    for document in documents:
        gists.setdefault(document["gist_id"], {
            "gist_id": document["gist_id"],
            "description": document["description"],
            "visibility": document["visibility"],
            "updated_iso": document["updated_iso"],
            "url": document["url"],
            "files": [],
        })["files"].append(document["filename"])

    summary = {
        "mode": mode,
        "gists": len(gists),
        "files": len(documents),
        "public_gists": sum(1 for g in gists.values() if g["visibility"] == "public"),
        "words": sum(d["words"] for d in documents),
        "facets": {
            "kind": facet_counts(documents, "kind"),
            "language": facet_counts(documents, "language"),
            "visibility": facet_counts(documents, "visibility"),
            "extension": dict(list(facet_counts(documents, "extension").items())[:30]),
        },
        "generated_from": "github.com/korczis gists",
    }

    name = "docs.json" if mode == "public" else "docs.full.json"
    size = write(os.path.join(SITE_DATA, name), records)
    write(os.path.join(SITE_DATA, "summary.json"), summary)
    print(f"{len(records)} records -> site/data/{name} ({size / 1e6:.2f} MB)")

    if mode == "full":
        chunks = read("chunks.ndjson")
        keep = ["id", "doc_id", "gist_id", "filename", "title", "section", "kind",
                "language", "visibility", "updated_iso", "url", "chunk_index", "text"]
        size = write(
            os.path.join(SITE_DATA, "chunks.full.json"),
            [{field: c[field] for field in keep} for c in chunks],
        )
        print(f"{len(chunks)} chunks -> site/data/chunks.full.json ({size / 1e6:.2f} MB)")

    print(f"summary: {summary['gists']} gists, {summary['files']} files, "
          f"{summary['words']:,} words")


if __name__ == "__main__":
    main()
