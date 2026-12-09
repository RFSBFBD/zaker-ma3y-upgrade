"""Split an approved source's text into citable chunks.

The admin pastes or uploads plain text with a light convention, so a citation can name a real place in the book:

    # الفصل: الجهاز الدوري        -> section heading (any number of # levels)
    ## الصمام المترالي            -> sub-heading, kept as the chunk's heading
    [ص 42]                        -> page marker (also accepts [[page:42]] or [p 42]); kept on every chunk after it

Chunks target ~900 characters so a retrieved chunk is small enough to quote and big enough to hold one idea.
A chunk never crosses a heading boundary; a very long paragraph is cut at sentence ends instead.
"""
from __future__ import annotations

import re

TARGET_CHARS = 900
MAX_CHUNK_CHARS = 1600
MAX_CHUNKS = 1500

_HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
_PAGE = re.compile(r"^\s*(?:\[\s*(?:ص|صفحة|p|page)\s*[:\s]?\s*([^\]]+?)\s*\]|\[\[\s*page\s*:\s*([^\]]+?)\s*\]\])\s*$", re.I)
_SENT_END = re.compile(r"(?<=[.!؟?])\s+")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _page_of(line: str) -> str | None:
    m = _PAGE.match(line)
    if not m:
        return None
    v = (m.group(1) or m.group(2) or "").strip()
    return v.translate(_DIGITS)[:20] or None


def _split_long(paragraph: str, limit: int) -> list[str]:
    if len(paragraph) <= limit:
        return [paragraph]
    out, cur = [], ""
    for sentence in _SENT_END.split(paragraph):
        sentence = sentence.strip()
        if not sentence:
            continue
        if cur and len(cur) + 1 + len(sentence) > limit:
            out.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}".strip()
    if cur:
        out.append(cur)
    # a single sentence longer than the limit is hard-cut, so one chunk never blows the prompt budget
    final: list[str] = []
    for p in out:
        while len(p) > MAX_CHUNK_CHARS:
            final.append(p[:MAX_CHUNK_CHARS])
            p = p[MAX_CHUNK_CHARS:]
        if p:
            final.append(p)
    return final


def chunk_text(text: str, target: int = TARGET_CHARS, max_chunks: int = MAX_CHUNKS) -> list[dict]:
    """Return [{n, heading, page, text}] with 1-based numbering, in reading order."""
    heading = ""
    page = ""
    chunks: list[dict] = []
    buf: list[str] = []

    def flush() -> None:
        if not buf:
            return
        body = "\n".join(buf).strip()
        buf.clear()
        if body:
            chunks.append({"n": len(chunks) + 1, "heading": heading, "page": page, "text": body})

    for raw_line in (text or "").replace("\r", "").split("\n"):
        line = raw_line.rstrip()
        page_marker = _page_of(line)
        if page_marker is not None:
            page = page_marker
            continue
        head = _HEAD.match(line)
        if head:
            flush()                       # a heading always starts a new chunk
            heading = head.group(2).strip()[:200]
            continue
        if not line.strip():
            if buf:
                flush()
            continue
        for part in _split_long(line.strip(), target):
            size = sum(len(b) + 1 for b in buf)
            if buf and size + len(part) > target:
                flush()
            buf.append(part)
    flush()
    for i, ch in enumerate(chunks):
        ch["n"] = i + 1
    return chunks[:max_chunks]


def plain_text(chunks: list[dict]) -> str:
    """Reassemble a source from its chunks (used for the admin preview and the checksum)."""
    return "\n\n".join(f"{c['text']}" for c in chunks)
