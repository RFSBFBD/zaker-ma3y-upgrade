"""A key already carrying its cap of concurrent calls goes behind every key that is not.

The score only nudged a busy key down; with four students at once on one key it stayed the leader and kept queueing.
"""
from app.orchestration import health, registry, router as router_mod
from test_ai_router import _setup


def _two_keys(db, monkeypatch, phone: str):
    ac, ah, ids, uid = _setup(db, monkeypatch, phone, [
        ("a-k", "openai_compat", {"base_url": "https://a.example", "model": "m"}),
        ("b-k", "openai_compat", {"base_url": "https://b.example", "model": "m"}),
    ])
    return uid


def test_a_key_at_its_cap_goes_behind_a_free_one(db, monkeypatch):
    uid = _two_keys(db, monkeypatch, "01277771121")
    p = registry.resolve(db, "quiz", user_id=uid)
    assert p.inflight_cap == 4
    second = p.candidates[1].label
    for _ in range(4):
        health.BOARD.start(second)                      # the second key is now carrying its cap
    try:
        p2 = registry.resolve(db, "quiz", user_id=uid)
        assert p2.candidates[0].label != second          # it is not the leader while another key is free
        plan = {c["provider"]: c for c in p2.plan()}
        assert plan[second]["over_cap"] is True and plan[second]["inflight"] == 4
    finally:
        for _ in range(4):
            health.BOARD.finish(second)


def test_a_cap_of_zero_leaves_the_order_alone(db, monkeypatch):
    uid = _two_keys(db, monkeypatch, "01277771122")
    p = router_mod.Router("quiz", registry.resolve(db, "quiz", user_id=uid).candidates, max_inflight_per_key=0)
    assert p.inflight_cap == 0 and all(not c.over_cap for c in p.candidates)
