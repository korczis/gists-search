"""Shared helpers for the gist-mirror tooling."""

import json
import os
import re
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, ".cache")
META = os.path.join(CACHE, "meta.jsonl")

NO_DESCRIPTION = "_(no description)_"
GIST_URL = "https://gist.github.com/korczis/{}"

# Gist ids are 7-8 char decimal (legacy) or 20/32 char hex.
ID_RE = re.compile(r"^[0-9a-f]{7,32}$")


def gist_dirs():
    """Every cloned gist directory name, sorted."""
    return sorted(
        name
        for name in os.listdir(ROOT)
        if ID_RE.match(name)
        and os.path.isdir(os.path.join(ROOT, name, ".git"))
    )


def load_meta():
    """API metadata keyed by gist id. Empty dict when the cache is absent."""
    if not os.path.exists(META):
        return {}
    meta = {}
    with open(META, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                record = json.loads(line)
                meta[record["id"]] = record
    return meta


def content_files(gist_id):
    """Files actually present in a clone. Gists are flat, so one level is enough."""
    path = os.path.join(ROOT, gist_id)
    return sorted(
        name
        for name in os.listdir(path)
        if name != ".git" and os.path.isfile(os.path.join(path, name))
    )


def clean(text):
    """Collapse whitespace so a value survives a TSV cell."""
    return re.sub(r"\s+", " ", (text or "")).strip()


def epoch(iso):
    """ISO-8601 Z timestamp -> unix seconds, for Meilisearch sorting."""
    if not iso:
        return 0
    return int(
        datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")
        .replace(tzinfo=timezone.utc)
        .timestamp()
    )
