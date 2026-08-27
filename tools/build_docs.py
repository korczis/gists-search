#!/usr/bin/env python3
"""Build the search feeds from the mirror.

Emits two NDJSON files into .cache/:
  documents.ndjson  one enriched document per file  (browse, facet, filter)
  chunks.ndjson     one document per section        (retrieval precision)

A whole file is the wrong retrieval unit -- a 26-minute report and a 40-line
script both collapse to a single hit. Chunks put the match on a section and carry
the heading path so you can see where you landed.

Files larger than MAX_CONTENT_BYTES and binaries keep their metadata but carry no
text; they stay findable by name and description.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chunk as chunker  # noqa: E402
import enrich  # noqa: E402
from common import (  # noqa: E402
    CACHE,
    GIST_URL,
    ROOT,
    clean,
    content_files,
    epoch,
    gist_dirs,
    load_meta,
)

DOCS_OUT = os.path.join(CACHE, "documents.ndjson")
CHUNKS_OUT = os.path.join(CACHE, "chunks.ndjson")

# Meilisearch primary keys accept only [A-Za-z0-9_-].
UNSAFE_ID = re.compile(r"[^A-Za-z0-9_-]")

MAX_CONTENT_BYTES = 1_000_000


def doc_id(gist_id, filename, taken):
    """Stable, collision-free document id within a gist."""
    base = f"{gist_id}__{UNSAFE_ID.sub('_', filename)}"
    candidate, n = base, 1
    while candidate in taken:
        n += 1
        candidate = f"{base}-{n}"
    taken.add(candidate)
    return candidate


def read_content(path, size):
    """(content, skip_reason). Empty reason means the content is indexed."""
    if size > MAX_CONTENT_BYTES:
        return "", "oversize"
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return "", "unreadable"
    if b"\x00" in raw:
        return "", "binary"
    try:
        return raw.decode("utf-8"), ""
    except UnicodeDecodeError:
        try:
            return raw.decode("latin-1"), ""
        except UnicodeDecodeError:
            return "", "binary"


def main():
    meta = load_meta()
    os.makedirs(CACHE, exist_ok=True)
    counts = {
        "docs": 0, "chunks": 0, "bytes": 0,
        "oversize": 0, "binary": 0, "unreadable": 0,
    }
    kinds, languages = {}, {}

    with open(DOCS_OUT, "w", encoding="utf-8") as docs_out, \
         open(CHUNKS_OUT, "w", encoding="utf-8") as chunks_out:

        for gist_id in gist_dirs():
            record = meta.get(gist_id, {})
            files = content_files(gist_id)
            description = clean(record.get("description"))
            visibility = "public" if record.get("public") else "secret"
            created = epoch(record.get("created_at"))
            updated = epoch(record.get("updated_at"))
            taken = set()

            for filename in files:
                path = os.path.join(ROOT, gist_id, filename)
                size = os.path.getsize(path)
                content, reason = read_content(path, size)
                if reason:
                    counts[reason] += 1
                extension = os.path.splitext(filename)[1].lstrip(".").lower() or "none"

                analysis = (
                    enrich.analyze(filename, extension, content)
                    if content
                    else {
                        "kind": enrich.classify(filename, extension, ""),
                        "language": "unknown",
                        "title": filename,
                        "outline": [],
                        "words": 0, "lines": 0, "reading_minutes": 0,
                        "n_headings": 0, "has_code": False, "has_tables": False,
                        "ico": [], "domains": [], "email_domains": [], "symbols": [],
                    }
                )
                kinds[analysis["kind"]] = kinds.get(analysis["kind"], 0) + 1
                languages[analysis["language"]] = languages.get(analysis["language"], 0) + 1

                identifier = doc_id(gist_id, filename, taken)
                shared = {
                    "gist_id": gist_id,
                    "filename": filename,
                    "extension": extension,
                    "description": description,
                    "visibility": visibility,
                    "created_at": created,
                    "updated_at": updated,
                    "created_iso": record.get("created_at", ""),
                    "updated_iso": record.get("updated_at", ""),
                    "url": GIST_URL.format(gist_id),
                    "kind": analysis["kind"],
                    "language": analysis["language"],
                    "title": analysis["title"],
                }

                document = dict(shared)
                document.update({
                    "id": identifier,
                    "size": size,
                    "n_files": len(files),
                    "has_content": not reason,
                    "skip_reason": reason,
                    "outline": analysis["outline"],
                    "words": analysis["words"],
                    "lines": analysis["lines"],
                    "reading_minutes": analysis["reading_minutes"],
                    "n_headings": analysis["n_headings"],
                    "has_code": analysis["has_code"],
                    "has_tables": analysis["has_tables"],
                    "ico": analysis["ico"],
                    "domains": analysis["domains"],
                    "email_domains": analysis["email_domains"],
                    "symbols": analysis["symbols"],
                    "content": content,
                })
                docs_out.write(json.dumps(document, ensure_ascii=False) + "\n")
                counts["docs"] += 1
                counts["bytes"] += len(content)

                pieces = chunker.chunk(content, analysis["kind"]) if content else []
                for piece in pieces:
                    part = dict(shared)
                    part.update({
                        "id": f"{identifier}__c{piece['index']:04d}",
                        "doc_id": identifier,
                        "chunk_index": piece["index"],
                        "n_chunks": len(pieces),
                        "section": piece["section"],
                        "heading_path": piece["heading_path"],
                        "text": piece["text"],
                        "chars": len(piece["text"]),
                    })
                    chunks_out.write(json.dumps(part, ensure_ascii=False) + "\n")
                    counts["chunks"] += 1

    print(
        f"{counts['docs']} documents -> {DOCS_OUT}\n"
        f"{counts['chunks']} chunks    -> {CHUNKS_OUT}\n"
        f"{counts['bytes'] / 1e6:.1f} MB indexed text; "
        f"content skipped: {counts['oversize']} oversize, {counts['binary']} binary, "
        f"{counts['unreadable']} unreadable"
    )
    print("kinds:    " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda x: -x[1])))
    print("language: " + ", ".join(f"{k} {v}" for k, v in sorted(languages.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
