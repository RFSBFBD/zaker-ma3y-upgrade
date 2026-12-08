"""Free near-duplicate check on the extracted TEXT (no model call, no stored fingerprints, same student only).

Two recordings of the same lecture never give identical text, so the exact hash (done before any AI work) is not enough.
After the text exists, it is compared with the student's other lectures by Jaccard similarity of word 3-grams.
Honest limit: this catches the same recording or the same document re-uploaded, or two transcriptions of the same audio.
It does not catch two different recordings of the same lecture by different people (different wording).
"""
from __future__ import annotations
import re
import zlib

_DIAC = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_HEAD = re.compile(r"^## .*$", re.M)
_WORD = re.compile(r"[\w]+", re.U)
DEFAULT_THRESHOLD = 0.85


def shingles(text: str, n: int = 3) -> set[int]:
    t = _DIAC.sub("", _HEAD.sub("", text)).lower()
    t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    w = _WORD.findall(t)
    if len(w) < n:
        return {zlib.crc32(" ".join(w).encode())} if w else set()
    return {zlib.crc32(" ".join(w[i:i + n]).encode()) for i in range(len(w) - n + 1)}


def similarity(a: set[int], b: set[int]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_duplicate(new_text: str, others: list[tuple[int, str, str]], threshold: float = DEFAULT_THRESHOLD) -> tuple[int, str, float] | None:
    """others: (lecture_id, title, transcript). Returns the most similar (id, title, score) at or above the threshold."""
    s = shingles(new_text)
    best: tuple[int, str, float] | None = None
    for lid, title, tx in others:
        sc = similarity(s, shingles(tx))
        if sc >= threshold and (best is None or sc > best[2]):
            best = (lid, title, sc)
    return best
