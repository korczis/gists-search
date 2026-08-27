"""Split a file into retrievable chunks.

A whole file is the wrong unit for search: a 26-minute Czech report and a 40-line
shell script both collapse to one hit with one crop. Chunks put the match on a
section, and the heading path tells you where in the document you landed.

Strategy per kind:
  prose  -- split at Markdown headings (code fences respected), then pack to size
  code   -- split at top-level definitions, else at blank lines
  other  -- fixed windows, capped, because logs and data dumps do not repay depth
"""

import re

TARGET_CHARS = 1200
MAX_CHARS = 2200
MIN_CHARS = 280
OVERLAP_CHARS = 150

MAX_CHUNKS_PROSE = 80
MAX_CHUNKS_OTHER = 20

HEADING_LINE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
FENCE_LINE = re.compile(r"^\s*(```|~~~)")
TOP_LEVEL_SYMBOL = re.compile(
    r"^(?:export\s+|public\s+|private\s+|async\s+)*"
    r"(?:def|class|function|fn|func|defmodule|defp|module|interface|type|struct|impl)\s"
)

PROSE_KINDS = {"note", "report", "readme", "transcript", "markup"}
CODE_KINDS = {"code", "config", "diff"}


def _heading_segments(text):
    """[(heading_path, body)] -- Markdown headings, ignoring anything inside a fence."""
    segments = []
    stack = []
    body = []
    path = []
    in_fence = False

    for line in text.splitlines():
        if FENCE_LINE.match(line):
            in_fence = not in_fence
        heading = None if in_fence else HEADING_LINE.match(line)
        if heading:
            if any(l.strip() for l in body):
                segments.append((list(path), "\n".join(body).strip()))
            body = []
            level = len(heading.group(1))
            title = re.sub(r"[*`_]", "", heading.group(2)).strip()
            stack = stack[: level - 1]
            stack.append(title)
            path = list(stack)
            body.append(line)
        else:
            body.append(line)

    if any(l.strip() for l in body):
        segments.append((list(path), "\n".join(body).strip()))
    return segments or [([], text.strip())]


def _code_segments(text):
    """Split at top-level definitions; fall back to blank-line paragraphs."""
    lines = text.splitlines()
    boundaries = [i for i, line in enumerate(lines) if TOP_LEVEL_SYMBOL.match(line)]
    if len(boundaries) < 2:
        return [([], block.strip()) for block in re.split(r"\n\s*\n\s*\n", text) if block.strip()]

    segments = []
    starts = [0] + boundaries if boundaries[0] != 0 else boundaries
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(lines)
        block = "\n".join(lines[start:end]).strip()
        if block:
            segments.append(([], block))
    return segments


def _split_oversized(body):
    """Break a long block at paragraph, then line, boundaries, with overlap."""
    if len(body) <= MAX_CHARS:
        return [body]

    pieces = []
    for paragraph in re.split(r"\n\s*\n", body):
        if len(paragraph) <= MAX_CHARS:
            pieces.append(paragraph)
            continue
        # A single paragraph over the limit: hard-wrap it on line boundaries.
        current = []
        length = 0
        for line in paragraph.splitlines(keepends=True):
            if length + len(line) > MAX_CHARS and current:
                pieces.append("".join(current))
                current, length = [], 0
            current.append(line)
            length += len(line)
        if current:
            pieces.append("".join(current))

    packed = []
    buffer = ""
    for piece in pieces:
        candidate = f"{buffer}\n\n{piece}" if buffer else piece
        if len(candidate) > TARGET_CHARS and buffer:
            packed.append(buffer)
            buffer = (buffer[-OVERLAP_CHARS:] + "\n\n" + piece) if OVERLAP_CHARS else piece
        else:
            buffer = candidate
    if buffer.strip():
        packed.append(buffer)
    return packed


def _pack(segments):
    """Greedily merge consecutive segments up to TARGET_CHARS, split oversized ones.

    Merging matters as much as splitting: a report with 69 headings would otherwise
    become 69 stub chunks, each too small to answer anything on its own.
    """
    chunks = []
    buffer_path, buffer_text = None, ""

    def flush():
        nonlocal buffer_path, buffer_text
        if buffer_text.strip():
            chunks.append((buffer_path or [], buffer_text.strip()))
        buffer_path, buffer_text = None, ""

    for path, body in segments:
        body = body.strip()
        if not body:
            continue
        if len(body) > MAX_CHARS:
            flush()
            for piece in _split_oversized(body):
                chunks.append((path, piece))
            continue
        if buffer_text and len(buffer_text) + len(body) > TARGET_CHARS:
            flush()
        buffer_path = buffer_path if buffer_text else path
        buffer_text = f"{buffer_text}\n\n{body}" if buffer_text else body
    flush()

    # A runt left at a boundary is folded back into its predecessor.
    merged = []
    for path, body in chunks:
        if merged and len(body) < MIN_CHARS and len(merged[-1][1]) + len(body) <= MAX_CHARS:
            merged[-1] = (merged[-1][0], merged[-1][1] + "\n\n" + body)
        else:
            merged.append((path, body))
    return merged


def _windows(text, limit):
    """Last resort for logs and data: plain fixed windows."""
    return [
        ([], text[start:start + MAX_CHARS])
        for start in range(0, min(len(text), limit * MAX_CHARS), MAX_CHARS)
    ]


def chunk(text, kind):
    """[{index, heading_path, section, text}] for one file."""
    text = text.strip()
    if not text:
        return []

    if kind in PROSE_KINDS:
        pairs = _pack(_heading_segments(text))[:MAX_CHUNKS_PROSE]
    elif kind in CODE_KINDS:
        pairs = _pack(_code_segments(text))[:MAX_CHUNKS_PROSE]
    else:
        pairs = _windows(text, MAX_CHUNKS_OTHER)

    return [
        {
            "index": index,
            "heading_path": path,
            "section": " › ".join(path) if path else "",
            "text": body,
        }
        for index, (path, body) in enumerate(pairs)
    ]
