#!/usr/bin/env python3
"""Serve site/ locally with the Meilisearch backend wired in.

The same page is what GitHub Pages serves; the only difference is config.js.
Deployed, it ships the committed static config (metadata index, no content).
Served here, config.js is generated per request with the local Meilisearch URL
and a SEARCH-ONLY key, which unlocks full-text and section-level search.

Uses MEILI_SEARCH_KEY and refuses to fall back to the master key -- the page runs
in a browser and its source is readable.
"""

import http.server
import json
import os
import sys
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(os.path.dirname(HERE), "site")
PORT = int(os.environ.get("GISTS_UI_PORT", "7790"))


def meili_url():
    if os.environ.get("MEILI_URL"):
        return os.environ["MEILI_URL"].rstrip("/")
    return f"http://{os.environ.get('MEILI_HTTP_ADDR', '127.0.0.1:7700')}"


def local_config():
    payload = {
        "backend": "meilisearch",
        "dataUrl": "data/docs.json",
        "summaryUrl": "data/summary.json",
        "meiliUrl": meili_url(),
        "meiliKey": os.environ["MEILI_SEARCH_KEY"],
        "meiliIndex": os.environ.get("MEILI_INDEX", "gists"),
        "note": "Local mode: full text of every file, plus section-level chunks. "
                "Nothing here is published.",
    }
    return ("window.GISTS_CONFIG = " + json.dumps(payload) + ";\n").encode("utf-8")


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE, **kwargs)

    def do_GET(self):  # noqa: N802
        if self.path.split("?")[0] == "/config.js":
            body = local_config()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass  # keep the terminal readable


def main():
    if not os.environ.get("MEILI_SEARCH_KEY"):
        raise SystemExit(
            "MEILI_SEARCH_KEY is not set. Run `direnv allow` in this directory, "
            "or source .envrc.local."
        )

    # Threading matters: Chrome opens speculative connections and a single-threaded
    # server stalls on them.
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    with http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        url = f"http://127.0.0.1:{PORT}/"
        print(f"gists UI on {url}  (Meilisearch at {meili_url()})")
        if "--no-open" not in sys.argv:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nstopped")


if __name__ == "__main__":
    main()
