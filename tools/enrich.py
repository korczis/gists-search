"""Per-file analysis: language, kind, title, outline, entities, statistics.

Everything here is deterministic and offline. It runs over all 2 771 files in a
couple of seconds, which is the point -- an LLM pass can be layered on top later
for the subset where these heuristics are not enough.
"""

import os
import re

# --- language ---------------------------------------------------------------

CZECH_DIACRITICS = set("ěščřžýáíéúůňťďóĚŠČŘŽÝÁÍÉÚŮŇŤĎÓ")
CZECH_STOPWORDS = re.compile(
    r"\b(je|se|na|že|pro|které|která|není|byl|byla|jako|nebo|podle|ale|jsou|"
    r"tak|když|této|jeho|jejich|může|bylo|tím|což|aby|při|už|také)\b",
    re.IGNORECASE,
)
ENGLISH_STOPWORDS = re.compile(
    r"\b(the|and|is|of|to|for|with|that|this|are|from|was|which|been|have|"
    r"will|would|there|their|about|into)\b",
    re.IGNORECASE,
)

# --- kinds ------------------------------------------------------------------

CODE_EXTENSIONS = {
    "rb", "js", "ts", "es6", "jsx", "tsx", "py", "go", "rs", "ex", "exs", "erl",
    "c", "h", "cpp", "cc", "hpp", "cs", "java", "kt", "swift", "php", "lua",
    "sh", "bash", "zsh", "zshrc", "fish", "pl", "r", "scala", "clj", "sql",
    "glsl", "vim", "el", "hs", "ml", "dart",
}
CONFIG_EXTENSIONS = {
    "yml", "yaml", "toml", "ini", "cfg", "conf", "properties", "env", "service",
    "plist", "gitconfig", "dockerfile", "tf", "hcl",
}
DATA_EXTENSIONS = {"json", "csv", "tsv", "xml", "ndjson", "jsonl", "geojson", "topojson"}
LOG_EXTENSIONS = {"log", "out", "err"}
DIFF_EXTENSIONS = {"diff", "patch"}
PROSE_EXTENSIONS = {"md", "markdown", "mdx", "txt", "rst", "org", "adoc", "none"}
MARKUP_EXTENSIONS = {"html", "htm", "svg", "css", "scss"}

TRANSCRIPT = re.compile(
    r"(ChatGPT|Claude said|You said:|^\s*(USER|ASSISTANT|HUMAN|SYSTEM)\s*:|"
    r"^#{1,3}\s*(User|Assistant|Prompt|Odpověď)\b|^\*\*(User|Assistant|Já|You)\*\*)",
    re.MULTILINE | re.IGNORECASE,
)
CODE_FENCE = re.compile(r"^```", re.MULTILINE)
TABLE_ROW = re.compile(r"^\|.*\|\s*$", re.MULTILINE)
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)
FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)
FM_TITLE = re.compile(r"^title:\s*[\"']?(.+?)[\"']?\s*$", re.MULTILINE)

# --- entities ---------------------------------------------------------------

ICO = re.compile(r"\bIČ[OQ]?[:\s]{0,3}(\d{8})\b", re.IGNORECASE)
URL = re.compile(r"https?://([\w.-]+)")
EMAIL = re.compile(r"\b[\w.+-]+@([\w-]+\.[a-z]{2,})\b", re.IGNORECASE)
SYMBOL = re.compile(
    r"^\s*(?:export\s+)?(?:def|class|function|fn|func|defmodule|defstruct|"
    r"module|interface|type|struct|impl)\s+([A-Za-z_][\w.:]*)",
    re.MULTILINE,
)


def detect_language(text):
    """cs / en / unknown. Diacritics alone are decisive; otherwise stop words vote."""
    sample = text[:20000]
    czech = len(CZECH_STOPWORDS.findall(sample)) + sum(
        1 for c in sample if c in CZECH_DIACRITICS
    ) // 4
    english = len(ENGLISH_STOPWORDS.findall(sample))
    if czech == 0 and english == 0:
        return "unknown"
    if czech > english * 1.15:
        return "cs"
    if english > czech * 1.15:
        return "en"
    return "mixed"


def classify(filename, extension, text):
    """Coarse document kind -- the facet that makes browsing 2 771 files tractable."""
    stem = os.path.splitext(filename)[0].lower()

    if extension in DIFF_EXTENSIONS:
        return "diff"
    if extension in LOG_EXTENSIONS or stem.endswith("log") or "-log" in stem:
        return "log"
    if extension in CODE_EXTENSIONS:
        return "code"
    if extension in CONFIG_EXTENSIONS or stem in {"dockerfile", "makefile", "justfile"}:
        return "config"
    if extension in DATA_EXTENSIONS:
        return "data"
    if extension in MARKUP_EXTENSIONS:
        return "markup"
    if extension not in PROSE_EXTENSIONS:
        return "other"

    # Prose: separate a transcript from a structured report from a loose note.
    if TRANSCRIPT.search(text[:8000]):
        return "transcript"
    if stem in {"readme", "index"} or stem.startswith("readme"):
        return "readme"
    headings = len(HEADING.findall(text))
    tables = len(TABLE_ROW.findall(text))
    if headings >= 5 and (tables >= 4 or len(text) > 8000):
        return "report"
    return "note"


def extract_title(text, filename):
    """First H1, front-matter title, or first substantial line."""
    matter = FRONT_MATTER.match(text)
    if matter:
        found = FM_TITLE.search(matter.group(1))
        if found:
            return found.group(1).strip()
        text = text[matter.end():]

    for level, heading in HEADING.findall(text[:4000]):
        if len(level) <= 2:
            return re.sub(r"[*`_]", "", heading).strip()[:200]

    for line in text[:2000].splitlines():
        stripped = line.strip().lstrip("#*->/ \t")
        if len(stripped) >= 3 and not stripped.startswith("```"):
            return stripped[:200]
    return filename


def outline(text, limit=40):
    """Heading texts in document order -- searchable and shown as a table of contents."""
    return [
        re.sub(r"[*`_]", "", heading).strip()[:120]
        for _, heading in HEADING.findall(text)
    ][:limit]


def entities(text):
    """Identifiers worth faceting on. Emails are reduced to domains -- the corpus is
    full of personal addresses and a domain is enough to find the document again."""
    sample = text[:400000]
    return {
        "ico": sorted(set(ICO.findall(sample)))[:20],
        "domains": sorted({d.lower().lstrip("www.") for d in URL.findall(sample)})[:30],
        "email_domains": sorted({d.lower() for d in EMAIL.findall(sample)})[:20],
        "symbols": sorted(set(SYMBOL.findall(sample)))[:40],
    }


def statistics(text):
    words = len(text.split())
    return {
        "words": words,
        "lines": text.count("\n") + 1,
        "reading_minutes": max(1, round(words / 220)) if words else 0,
        "n_headings": len(HEADING.findall(text)),
        "has_code": bool(CODE_FENCE.search(text)),
        "has_tables": len(TABLE_ROW.findall(text)) >= 2,
    }


def analyze(filename, extension, text):
    """Everything above, in one record."""
    record = {
        "kind": classify(filename, extension, text),
        "language": detect_language(text),
        "title": extract_title(text, filename),
        "outline": outline(text),
    }
    record.update(statistics(text))
    record.update(entities(text))
    return record
