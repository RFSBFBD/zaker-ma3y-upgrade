from __future__ import annotations
import json
import math
import httpx
from app.orchestration import embed
from app.orchestration.study import Segment, retrieve
from app.models import Lecture

ACCT = "0123456789abcdef0123456789abcdef"
TEXT = "الميرتال عضو افتراضي وزنه 340 جرام.\n\nعلاج الالتهاب الحاد دوا اسمه ترافينول لمدة 7 أيام.\n\nالوقاية بتعتمد على تجنب المجهود بعد الصيام."


def fake_client(calls):
    """Maps each text to a 3-d vector by topic: 'weight', 'drug', 'prevention'. Questions without a topic word get a far-away vector."""
    def vec(t):
        a, b, c = ("وزن" in t or "جرام" in t), ("دوا" in t or "علاج" in t or "ترافينول" in t), ("وقاية" in t or "الوقاية" in t or "الصيام" in t)
        return [float(a), float(b), float(c), 0.0] if (a or b or c) else [0.0, 0.0, 0.0, 1.0]
    def h(req):
        calls.append(1)
        return httpx.Response(200, json={"success": True, "result": {"data": [vec(t) for t in json.loads(req.content)["text"]]}})
    return httpx.Client(transport=httpx.MockTransport(h))


SEGS = [Segment(i + 1, t) for i, t in enumerate(TEXT.split("\n\n"))]


class Lec:       # stands in for the Lecture row
    seg_vecs = None
    seg_vecs_sha = None


def test_vectors_pack_round_trip_and_are_cached(monkeypatch):
    calls: list = []
    monkeypatch.setattr(embed, "client_factory", lambda: fake_client(calls))
    lec, segs = Lec(), SEGS
    v1 = embed.lecture_vectors(None, lec, [s.text for s in segs], (ACCT, "t"))
    n = len(calls)
    v2 = embed.lecture_vectors(None, lec, [s.text for s in segs], (ACCT, "t"))
    assert v1 == v2 and len(calls) == n and lec.seg_vecs               # second time: from the stored bytes, no API call
    embed.lecture_vectors(None, lec, [s.text for s in segs][:2], (ACCT, "t"))
    assert len(calls) == n + 1                                          # segments changed: recomputed


def test_hybrid_finds_a_paraphrase_the_word_search_misses(monkeypatch):
    monkeypatch.setattr(embed, "client_factory", lambda: fake_client([]))
    monkeypatch.setattr(embed, "credentials", lambda db: (ACCT, "t"))
    segs = SEGS
    q = "كم الدوا ده يستمر؟"                                              # shares no word with the drug segment except none useful
    assert not any("ترافينول" in s.text for s in retrieve(segs, "كام يوم بياخد المريض؟", 1))
    hy = embed.hybrid_hits(None, Lec(), segs, q, retrieve(segs, q, 5), 1)
    assert hy and "ترافينول" in hy[0].text


def test_off_topic_without_shared_words_is_left_to_abstain(monkeypatch):
    monkeypatch.setattr(embed, "client_factory", lambda: fake_client([]))
    monkeypatch.setattr(embed, "credentials", lambda db: (ACCT, "t"))
    segs = SEGS
    assert embed.hybrid_hits(None, Lec(), segs, "مين رئيس اليابان؟", [], 5) is None


def test_failures_fall_back_to_none(monkeypatch):
    monkeypatch.setattr(embed, "credentials", lambda db: (ACCT, "t"))
    monkeypatch.setattr(embed, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429))))
    assert embed.hybrid_hits(None, Lec(), SEGS, "وزن الجهاز", [], 3) is None
    monkeypatch.setattr(embed, "credentials", lambda db: None)
    assert embed.hybrid_hits(None, Lec(), SEGS, "وزن الجهاز", [], 3) is None
    assert embed.embed(["x"], ("../x", "t")) is None                    # the id goes into the URL path


def test_rrf_merges_rankings():
    assert embed.rrf([[1, 2, 3], [3, 2, 1]])[:1] in ([2], [1], [3]) and set(embed.rrf([[1, 2], [3]])) == {1, 2, 3}
    assert embed.rrf([[5, 6], [5, 7]])[0] == 5
