#!/usr/bin/env python3
"""Query the gists index from the shell.

  tools/search.py "meilisearch"
  tools/search.py "due diligence" --filter 'visibility = public' --limit 5
  tools/search.py "" --filter 'extension = ex' --sort 'updated_at:desc'
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

INDEX = os.environ.get("MEILI_INDEX", "gists")
KEY = os.environ.get("MEILI_MASTER_KEY", "")


def host():
    if os.environ.get("MEILI_URL"):
        return os.environ["MEILI_URL"].rstrip("/")
    return f"http://{os.environ.get('MEILI_HTTP_ADDR', '127.0.0.1:7700')}"


def search(body):
    headers = {"Content-Type": "application/json"}
    if KEY:
        headers["Authorization"] = f"Bearer {KEY}"
    req = urllib.request.Request(
        f"{host()}/indexes/{INDEX}/search",
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raise SystemExit(err.read().decode("utf-8", "replace")) from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("-f", "--filter", default=None)
    parser.add_argument("-s", "--sort", default=None, help="e.g. updated_at:desc")
    parser.add_argument("-n", "--limit", type=int, default=20)
    parser.add_argument("--json", action="store_true", help="raw response")
    args = parser.parse_args()

    body = {
        "q": args.query,
        "limit": args.limit,
        "attributesToRetrieve": [
            "gist_id",
            "filename",
            "description",
            "visibility",
            "updated_iso",
            "url",
        ],
        "attributesToCrop": ["content"],
        "cropLength": 30,
        "attributesToHighlight": ["content"],
        "highlightPreTag": "\033[1;33m",
        "highlightPostTag": "\033[0m",
    }
    if args.filter:
        body["filter"] = args.filter
    if args.sort:
        body["sort"] = [args.sort]

    result = search(body)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"{result['estimatedTotalHits']} hits ({result['processingTimeMs']} ms)\n")
    for hit in result["hits"]:
        label = hit.get("description") or "(no description)"
        print(
            f"\033[1m{hit['gist_id']}/{hit['filename']}\033[0m  "
            f"[{hit['visibility']}, {hit['updated_iso'][:10]}]"
        )
        print(f"  {label}")
        snippet = hit.get("_formatted", {}).get("content", "").replace("\n", " ")
        if snippet.strip():
            print(f"  …{snippet.strip()}…")
        print(f"  {hit['url']}\n")


if __name__ == "__main__":
    main()
