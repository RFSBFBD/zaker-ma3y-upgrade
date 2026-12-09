"""'This part is unclear': pick the lecture concept closest to a section so the self-rating, the simpler
re-explanation and the check question all target the same thing. Lexical overlap only, no model call."""
from __future__ import annotations
import re
from .intent import norm


def _words(t: str) -> set[str]:
    return {w for w in re.split(r"\W+", norm(t)) if len(w) > 2}


def pick_concept(title: str, text: str, concepts: list[str]) -> str | None:
    """Best concept for a section: most shared words, title weighted double. None when nothing overlaps."""
    tw, bw = _words(title), _words(text)
    best, score = None, 0
    for c in concepts:
        cw = _words(c)
        s = 2 * len(cw & tw) + len(cw & bw)
        if s > score:
            best, score = c, s
    return best
