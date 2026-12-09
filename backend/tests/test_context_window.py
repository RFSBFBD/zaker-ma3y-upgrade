"""The context window the answer model sees.

Measured 2026-12-09 on a 1-page English lecture with an Arabic question: retrieval found the right segment, but the model
was handed only the 2 retrieved segments out of 10 and answered "not in the segments" — three models, 10 of 10 samples.
Handing it the whole lecture dropped the wrong refusals to zero. These tests pin the window rules so a later change
cannot silently shrink it back, and pin the cap that keeps a long lecture from inflating the prompt and the bill.
"""
from __future__ import annotations

from app.orchestration.study import CONTEXT_CHAR_CAP, Segment, expand


def _segs(n: int) -> list[Segment]:
    return [Segment(i + 1, f"segment {i + 1} text") for i in range(n)]


def test_small_lecture_is_given_whole() -> None:
    segs = _segs(10)
    assert [s.n for s in expand([segs[4]], segs)] == list(range(1, 11))


def test_long_lecture_gets_hit_and_neighbours_in_reading_order() -> None:
    segs = _segs(200)
    got = [s.n for s in expand([segs[99]], segs)]
    assert got == [99, 100, 101]


def test_two_hits_do_not_duplicate_shared_neighbours() -> None:
    segs = _segs(200)
    got = [s.n for s in expand([segs[99], segs[100]], segs)]
    assert got == [99, 100, 101, 102]


def test_cap_stops_the_window_from_growing() -> None:
    segs = _segs(200)
    got = expand([segs[99]], segs, max_chars=5)
    assert len(got) == 1


def test_no_hits_returns_nothing_to_expand() -> None:
    assert expand([], _segs(200)) == []


def test_cap_is_a_real_ceiling() -> None:
    assert CONTEXT_CHAR_CAP <= 12000
