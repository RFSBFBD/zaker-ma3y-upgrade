"""Key health is shared through the database, not only through one process's memory.

The in-process board is private: the API and the worker each had their own, so a key one found dead looked brand new to
the other. ai_call_log is written by every attempt in every process, so a cached aggregate of it is the shared view
(no Redis, no new infrastructure).
"""
from datetime import datetime, timezone

from app.models import AiCallLog
from app.orchestration import health, registry, router as router_mod
from test_ai_router import _setup


def _call(db, label: str, ok: bool = True, ms: int = 100) -> None:
    db.add(AiCallLog(provider=label, task="qa", model="m", ms=ms, ok=ok, error="" if ok else "ProviderError",
                     created_at=datetime.now(timezone.utc)))
    db.flush()


def test_the_snapshot_aggregates_the_last_quarter_of_an_hour(db):
    health.reset_db_cache()
    for _ in range(3):
        _call(db, "snap-k", True, 100)
    _call(db, "snap-k", False, 400)
    db.commit()
    snap = health.db_snapshot(db)
    assert snap["snap-k"] == {"calls": 4, "ok": 3, "fail": 1, "avg_ms": 175, "success_rate": 75.0}


def test_the_snapshot_is_cached_and_can_be_reset(db):
    health.reset_db_cache()
    _call(db, "cache-k", True, 100)
    db.commit()
    first = health.db_snapshot(db)["cache-k"]["calls"]
    _call(db, "cache-k", True, 100)
    db.commit()
    assert health.db_snapshot(db)["cache-k"]["calls"] == first      # served from the cache
    health.reset_db_cache()
    assert health.db_snapshot(db)["cache-k"]["calls"] == first + 1  # fresh read


def test_a_key_the_database_says_is_failing_does_not_lead(db):
    bad = {"ok": 0, "fail": 5, "avg_ms": 900, "success_rate": 0.0}
    good = {"ok": 5, "fail": 0, "avg_ms": 300, "success_rate": 100.0}
    assert health.BOARD.score("cold-good", prior=good) > health.BOARD.score("cold-bad", prior=bad)


def test_the_router_gets_the_shared_view(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771131", [("sh-k", "openai_compat", {"base_url": "https://sh.example", "model": "m"})])
    _call(db, "sh-k", True, 120)
    db.commit()
    health.reset_db_cache()
    p = registry.resolve(db, "qa", user_id=uid)
    assert isinstance(p, router_mod.Router)
    assert p.priors.get("sh-k", {}).get("ok") == 1
