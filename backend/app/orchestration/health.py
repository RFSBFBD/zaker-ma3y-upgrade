"""How healthy each key looks right now: how fast it answers, how often it fails, and how many requests it carries.

The router asks this board for a score per key and sends work to the best one. It lives in the process (one per
API worker), so it is a live signal, not a database fact: it is deliberately cheap, lock-guarded, and it never
raises. The durable record of every call is the ``ai_call_log`` row the router writes next to it.

Two consequences worth knowing:
- a key that just failed twice in a row is pushed down the order without being disabled: one bad minute must not
  take a working key out of service;
- a key nobody has called yet starts level with a proven average key, so a new key is tried as soon as the keys
  ahead of it are slower or failing, while the weighted spread at resolve time already sends it its share.
"""
from __future__ import annotations
import threading
import time
from dataclasses import dataclass

ALPHA = 0.3          # EWMA weight for a new sample: reacts to a slow patch within a few calls
UNKNOWN_BONUS = 1.0   # a key with no history yet: neither punished nor promoted
FAIL_STREAK_PENALTY = 0.3


@dataclass
class KeyStat:
    samples: int = 0
    ok: int = 0
    fail: int = 0
    streak: int = 0            # consecutive failures
    ewma_ms: float = 0.0
    last_error: str = ""
    last_ok_at: float = 0.0
    inflight: int = 0


class Board:
    """Thread-safe health of every key, keyed by the provider's label (its admin name, cut to 30 chars)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._keys: dict[str, KeyStat] = {}

    def reset(self) -> None:
        with self._lock:
            self._keys.clear()

    def _get(self, label: str) -> KeyStat:
        k = self._keys.get(label)
        if k is None:
            k = self._keys[label] = KeyStat()
        return k

    def start(self, label: str) -> None:
        with self._lock:
            self._get(label).inflight += 1

    def finish(self, label: str) -> None:
        with self._lock:
            k = self._get(label)
            k.inflight = max(0, k.inflight - 1)

    def ok(self, label: str, ms: int) -> None:
        with self._lock:
            k = self._get(label)
            k.samples += 1
            k.ok += 1
            k.streak = 0
            k.ewma_ms = ms if k.samples == 1 else ALPHA * ms + (1 - ALPHA) * k.ewma_ms
            k.last_ok_at = time.time()

    def fail(self, label: str, error: str) -> None:
        with self._lock:
            k = self._get(label)
            k.samples += 1
            k.fail += 1
            k.streak += 1
            k.last_error = (error or "")[:40]

    def snapshot(self, label: str) -> dict:
        with self._lock:
            k = self._keys.get(label)
            if k is None:
                return {"samples": 0, "ok": 0, "fail": 0, "ewma_ms": 0, "inflight": 0, "last_error": "", "success_rate": None, "streak": 0}
            return {"samples": k.samples, "ok": k.ok, "fail": k.fail, "ewma_ms": int(k.ewma_ms), "inflight": k.inflight,
                    "last_error": k.last_error, "streak": k.streak,
                    "success_rate": round(100 * k.ok / k.samples, 1) if k.samples else None}

    def score(self, label: str, weight: int = 100, remaining: float = 1.0, tier_fit: bool = False) -> float:
        """Higher is better. Never raises: an unknown label is simply an unknown key."""
        try:
            with self._lock:
                k = self._keys.get(label)
                if k is None or k.samples == 0:
                    base = UNKNOWN_BONUS
                    inflight = k.inflight if k else 0
                else:
                    success = k.ok / max(1, k.ok + k.fail)
                    base = 0.25 + 0.75 * success
                    base *= 2.0 / (2.0 + k.ewma_ms / 1000.0)     # 1.0 at 0 ms, 0.5 at 2 s, 0.33 at 4 s
                    if k.streak >= 2:
                        base *= FAIL_STREAK_PENALTY
                    inflight = k.inflight
            base *= 1.0 / (1.0 + 0.5 * max(0, inflight))          # a busy key is a slower key
            base *= max(0.05, min(1.0, remaining))                # little quota left: save it for later
            base *= max(1, weight) / 100.0                        # the admin's weight still means something
            if tier_fit:
                base *= 1.35                                      # the tier this difficulty asks for
            return base
        except Exception:  # noqa: BLE001 - scoring must never break a request
            return 1.0


BOARD = Board()
