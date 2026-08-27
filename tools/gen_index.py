#!/usr/bin/env python3
"""Regenerate index.tsv and INDEX.md from .cache/meta.jsonl plus the working tree.

Both catalogue files are generated artefacts -- edit this script, never them.

Ordering: gists with a description first, case-insensitively by description;
undescribed gists after them, most recently updated first.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (  # noqa: E402
    NO_DESCRIPTION,
    ROOT,
    clean,
    content_files,
    epoch,
    gist_dirs,
    load_meta,
)

MAX_FILES_SHOWN = 4


def build_rows():
    meta = load_meta()
    rows = []
    for gist_id in gist_dirs():
        record = meta.get(gist_id, {})
        files = content_files(gist_id) or record.get("files", [])
        rows.append(
            {
                "id": gist_id,
                "visibility": "public" if record.get("public") else "secret",
                "description": clean(record.get("description")),
                "files": files,
                "updated": epoch(record.get("updated_at")),
            }
        )
    described = sorted(
        (r for r in rows if r["description"]), key=lambda r: r["description"].lower()
    )
    undescribed = sorted(
        (r for r in rows if not r["description"]), key=lambda r: -r["updated"]
    )
    return described + undescribed


def write_tsv(rows, path):
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(
                "\t".join(
                    [
                        row["id"],
                        row["visibility"],
                        row["description"],
                        ";".join(row["files"]),
                    ]
                )
                + "\n"
            )


def write_markdown(rows, path):
    public = sum(1 for r in rows if r["visibility"] == "public")
    secret = len(rows) - public
    shown = lambda fs: ", ".join(fs[:MAX_FILES_SHOWN]) + (  # noqa: E731
        " …" if len(fs) > MAX_FILES_SHOWN else ""
    )
    cell = lambda s: s.replace("|", "\\|")  # noqa: E731

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# Gists\n\n")
        fh.write(
            f"{len(rows)} gists cloned from github.com/korczis "
            f"({public} public, {secret} secret).\n\n"
        )
        fh.write("| Description | Files | Vis | ID |\n|---|---|---|---|\n")
        for row in rows:
            description = cell(row["description"]) or NO_DESCRIPTION
            fh.write(
                f"| {description} | {cell(shown(row['files']))} "
                f"| {'pub' if row['visibility'] == 'public' else 'sec'} "
                f"| [`{row['id']}`]({row['id']}/) |\n"
            )


def main():
    rows = build_rows()
    write_tsv(rows, os.path.join(ROOT, "index.tsv"))
    write_markdown(rows, os.path.join(ROOT, "INDEX.md"))
    print(f"{len(rows)} gists -> index.tsv, INDEX.md")


if __name__ == "__main__":
    main()
