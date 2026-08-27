#!/usr/bin/env python3
"""Import .cache/documents.ndjson into Meilisearch.

Connection comes from the environment -- never hardcode the key:
  MEILI_URL         default http://127.0.0.1:7700 (or derived from MEILI_HTTP_ADDR)
  MEILI_MASTER_KEY  required when the instance is keyed
  MEILI_INDEX       default "gists"

Documents are pushed as NDJSON in byte-bounded batches; each batch's task is
awaited so a failure surfaces immediately instead of silently queueing.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import CACHE  # noqa: E402
INDEX = os.environ.get("MEILI_INDEX", "gists")
KEY = os.environ.get("MEILI_MASTER_KEY", "")
BATCH_BYTES = 8_000_000
POLL_SECONDS = 0.5
TASK_TIMEOUT = 900

FEEDS = {
    # index suffix -> (feed file, settings)
    "": (
        "documents.ndjson",
        {
            # Order is priority: a title hit outranks a description hit outranks body text.
            "searchableAttributes": ["title", "description", "filename", "outline", "content"],
            "filterableAttributes": [
                "visibility", "extension", "gist_id", "has_content", "kind", "language",
                "has_code", "has_tables", "created_at", "updated_at", "size", "words",
                "ico", "domains",
            ],
            "sortableAttributes": ["updated_at", "created_at", "size", "words"],
            "stopWords": [],
            "displayedAttributes": ["*"],
        },
    ),
    "_chunks": (
        "chunks.ndjson",
        {
            "searchableAttributes": ["title", "section", "description", "filename", "text"],
            "filterableAttributes": [
                "visibility", "extension", "gist_id", "doc_id", "kind", "language",
                "created_at", "updated_at", "chunk_index",
            ],
            "sortableAttributes": ["updated_at", "created_at", "chunk_index"],
            "stopWords": [],
            "displayedAttributes": ["*"],
        },
    ),
}

def host():
    if os.environ.get("MEILI_URL"):
        return os.environ["MEILI_URL"].rstrip("/")
    addr = os.environ.get("MEILI_HTTP_ADDR", "127.0.0.1:7700")
    return f"http://{addr}"


def request(method, path, body=None, content_type="application/json"):
    url = f"{host()}{path}"
    headers = {"Content-Type": content_type}
    if KEY:
        headers["Authorization"] = f"Bearer {KEY}"
    data = body if isinstance(body, bytes) else (
        json.dumps(body).encode("utf-8") if body is not None else None
    )
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as response:
            payload = response.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")
        raise SystemExit(f"{method} {path} -> {err.code}: {detail}") from None
    return json.loads(payload) if payload else {}


def await_task(uid, label, tolerate=()):
    """Block until a task settles. Error codes in `tolerate` are not failures."""
    deadline = time.time() + TASK_TIMEOUT
    while time.time() < deadline:
        task = request("GET", f"/tasks/{uid}")
        status = task["status"]
        if status == "succeeded":
            return task
        if status in ("failed", "canceled"):
            code = (task.get("error") or {}).get("code")
            if code in tolerate:
                return task
            raise SystemExit(f"{label}: task {uid} {status}: {task.get('error')}")
        time.sleep(POLL_SECONDS)
    raise SystemExit(f"{label}: task {uid} timed out after {TASK_TIMEOUT}s")


def batches(path):
    """Yield NDJSON chunks bounded by BATCH_BYTES, never splitting a line."""
    chunk, size = [], 0
    with open(path, "rb") as fh:
        for line in fh:
            if size + len(line) > BATCH_BYTES and chunk:
                yield b"".join(chunk), len(chunk)
                chunk, size = [], 0
            chunk.append(line)
            size += len(line)
    if chunk:
        yield b"".join(chunk), len(chunk)


def load_feed(index, feed_file, settings):
    path = os.path.join(CACHE, feed_file)
    if not os.path.exists(path):
        raise SystemExit(f"missing {path} -- run tools/build_docs.py first")

    print(f"index {index}")
    # Creating an index that already exists is the normal re-run path.
    created = request("POST", "/indexes", {"uid": index, "primaryKey": "id"})
    await_task(created["taskUid"], "create index", tolerate=("index_already_exists",))
    await_task(request("PATCH", f"/indexes/{index}/settings", settings)["taskUid"], "settings")

    total = 0
    for payload, count in batches(path):
        uid = request(
            "POST",
            f"/indexes/{index}/documents",
            payload,
            content_type="application/x-ndjson",
        )["taskUid"]
        await_task(uid, "documents")
        total += count
        print(f"  {total} documents")

    stats = request("GET", f"/indexes/{index}/stats")
    print(f"  done: {stats['numberOfDocuments']} documents\n")


def main():
    print(f"target {host()}")
    only = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
    for suffix, (feed_file, settings) in FEEDS.items():
        index = INDEX + suffix
        if only and only != index:
            continue
        load_feed(index, feed_file, settings)


if __name__ == "__main__":
    main()
