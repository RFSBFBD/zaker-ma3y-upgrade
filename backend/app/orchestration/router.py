"""The AI router: one place that decides which key serves a request, runs it in parallel when that helps, and
counts every token.

Before this module a request walked a fixed chain: the route's provider, then the primary, then the fallbacks by
priority. That is a failover list, not a router. This one looks at the work first:

1. **Lane and difficulty** (``lanes.py``): a student's question, bulk study material, a drill, video analysis, an
   admin task. Difficulty (light / standard / heavy) says which tier should lead.
2. **Health** (``health.py``): each key's success rate, average latency and how many requests it is carrying.
3. **Race**: for the lanes a student is waiting on, if the leading key has not answered after
   ``ai_router_race_ms``, a second healthy key starts the same call in parallel and the first good answer is the
   one returned. The student never sees a router, only a reply that arrives.
4. **Failover**: a key that fails, hits 429 or rejects its key is cooled down and the next one takes the same
   prompt. A transient failure (transport, 5xx) is retried once on the same key first.
5. **Accounting**: every attempt, including the losing side of a race, is written to ``ai_call_log`` with its
   tokens, cost, lane, difficulty and latency, so the admin's numbers are the real numbers.

Nothing here reads or writes prompt text into logs: the error class only, never the content.
"""
from __future__ import annotations
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import health, lanes
from .provider import AiProvider, GenResult, ProviderError, TransientProviderError

COOLDOWN_QUOTA = timedelta(minutes=15)
COOLDOWN_AUTH = timedelta(minutes=30)
WARN_AT = 0.8

_lock = threading.Lock()
_races = {"started": 0, "first_won": 0, "second_won": 0}
_TIMEOUT_OK: dict[tuple[str, str], bool] = {}


def _accepts_timeout(provider: object, fn: str) -> bool:
    """Does this provider method take a per-call timeout? Cached per (class, method): the answer lane passes one, a stub
    provider in a test that does not take it simply keeps the client default instead of failing with a TypeError."""
    key = (type(provider).__name__, fn)
    ok = _TIMEOUT_OK.get(key)
    if ok is None:
        try:
            import inspect
            ok = "timeout" in inspect.signature(getattr(provider, fn)).parameters
        except (TypeError, ValueError):
            ok = False
        _TIMEOUT_OK[key] = ok
    return ok
_local = threading.local()   # set inside parallel(): a worker never starts a race of its own


def race_stats() -> dict:
    with _lock:
        return dict(_races)


def reset_race_stats() -> None:
    with _lock:
        for k in _races:
            _races[k] = 0


def _count(key: str) -> None:
    with _lock:
        _races[key] = _races.get(key, 0) + 1


_WRR: dict[str, float] = {}
_wrr_lock = threading.Lock()


def reset_wrr() -> None:
    """Forget the distribution state (tests, and a full settings change)."""
    with _wrr_lock:
        _WRR.clear()


def _routeable(c: Candidate) -> bool:
    """May this key take a request at all? A zero-quality key never may, and neither may a paid key with no ceiling."""
    if c.skipped or c.quality <= 0:
        return False
    if not c.free and c.daily_usd <= 0:
        return False                      # paid with no ceiling: never spend money nobody capped
    if c.daily_usd and c.spent_usd >= c.daily_usd:
        return False
    return c.remaining() > 0.1


def pick_weighted(eligible: list[Candidate]) -> Candidate:
    """Smooth weighted round-robin: deterministic, and over any run of picks each key gets its share in proportion to
    weight x quality. Deterministic on purpose - a test can count the exact split, and a random pick cannot be proven."""
    with _wrr_lock:
        # weight x quality is the admin's and the measurement's say; the live health score lets a key that keeps failing
        # on production traffic lose share on its own, without anyone editing a number.
        def _share(c: Candidate) -> int:
            w = float(c.weight or 100)
            # board.score already folds the weight in; divide it back out so weight is counted once
            live = min(1.5, max(0.25, float(c.score or 1.0) / (w / 100.0)))
            return max(1, int(round(c.weight * max(0.0, c.quality) * live)))
        shares = {c.label: _share(c) for c in eligible}
        total = sum(shares.values())
        for c in eligible:
            _WRR[c.label] = _WRR.get(c.label, 0.0) + shares[c.label]
        pick = max(eligible, key=lambda c: (_WRR[c.label], -c.priority, -(c.row_id or 0)))
        _WRR[pick.label] = _WRR.get(pick.label, 0.0) - total
        return pick


@dataclass
class Candidate:
    """One configured key, as the router sees it: the provider object plus the facts routing needs."""
    provider: AiProvider
    label: str
    tier: int
    weight: int = 100
    priority: int = 100
    row_id: int | None = None
    model: str = ""
    daily_requests: int = 0
    daily_tokens: int = 0
    used_requests: int = 0
    used_tokens: int = 0
    quality: float = 1.0         # measured on the five acceptance cases; 0 = never routed to (leaks, invents, breaks language)
    daily_usd: float = 0.0       # this row's own money ceiling for the day; 0 = no paid spending on this row at all
    spent_usd: float = 0.0       # what this row actually spent today, from ai_call_log
    disabled_reason: str = ""    # why the distributor will not route to it, in words an admin can act on
    skipped: bool = False        # cooling down, or over a daily limit the admin set
    score: float = 0.0
    inflight: int = 0            # requests this key is carrying right now (live, from the health board)
    over_cap: bool = False       # carrying its cap of concurrent requests: it goes behind every key that is not

    def remaining(self) -> float:
        """The share of this key's daily allowance that is still unused (1.0 when the admin set no limit)."""
        parts = []
        if self.daily_requests:
            parts.append(max(0.0, 1.0 - self.used_requests / self.daily_requests))
        if self.daily_tokens:
            parts.append(max(0.0, 1.0 - self.used_tokens / self.daily_tokens))
        return min(parts) if parts else 1.0

    @property
    def free(self) -> bool:
        """Tier 1 costs no money: the free allocation (Cloudflare Workers AI) or a model on our own machine.

        Its calls still spend something real (neurons, GPU time, a daily allowance the provider meters), so tokens and
        request counts are recorded as usual. What must stay at zero is the money counter: charging the paid rate for a
        free call closes a student's daily budget on work that cost nothing.
        """
        return self.tier == 1


def order(candidates: list[Candidate], difficulty: str, board: health.Board | None = None, pinned: bool = True,
          escalate: bool = True, inflight_cap: int = 0, priors: dict[str, dict] | None = None,
          distribute: bool = False) -> list[Candidate]:
    """Who leads, and who comes next.

    A route the admin pinned by hand is a decision, not a hint: that key leads, and the router's job is to make the
    rest of the chain smarter. With no pinned route the admin's primary leads, and only a heavy request is escalated
    to the paid tier (see below). Everyone after the leader is ordered by health, latency, load, remaining quota and
    tier fit, so the second key tried is the one most likely to answer fast.
    """
    board = board or health.BOARD
    want_tier = lanes.tier_preference(difficulty)
    priors = priors or {}
    for c in candidates:
        c.score = board.score(c.label, c.weight, c.remaining(), tier_fit=bool(want_tier) and c.tier == want_tier,
                              prior=priors.get(c.label))
        c.inflight = int(board.snapshot(c.label).get("inflight", 0) or 0)
        c.over_cap = bool(inflight_cap and c.inflight >= inflight_cap)
    if distribute:
        # No hierarchy: every routeable key shares the traffic in proportion to weight x quality. The rest of the chain
        # stays ordered by health, so a failure still moves to the next most likely key.
        pool = [c for c in candidates if _routeable(c)] or [c for c in candidates if not c.skipped and c.quality > 0]
        leader = pick_weighted(pool) if pool else candidates[0]
        ordered = [leader] + sorted([c for c in candidates if c is not leader], key=lambda c: (-c.score, c.priority, c.row_id or 0))
    elif pinned:
        ordered = candidates[:1] + sorted(candidates[1:], key=lambda c: (-c.score, c.priority, c.row_id or 0))
    else:
        # No route pinned by hand: the admin's primary leads, but a heavy request is escalated to the paid tier when the
        # primary is on the free one. Heavy means a big prompt or a task that is heavy by nature (video analysis), and
        # that is exactly the work where a cheap model starts making things up. Light work is never pulled off the
        # primary: the admin chose that key, and saving a fraction of a cent is not a reason to overrule them.
        leader = candidates[0]
        if escalate and want_tier == 2 and leader.tier != 2:
            paid = [c for c in candidates if c.tier == 2 and not c.skipped]
            if paid:
                leader = max(paid, key=lambda c: (c.score, -c.priority, -(c.row_id or 0)))
        ordered = [leader] + sorted([c for c in candidates if c is not leader], key=lambda c: (-c.score, c.priority, c.row_id or 0))
    # A key already carrying its cap of concurrent requests goes behind every key that is not. The leader keeps its
    # place (a pinned route is the admin's decision, and with one key there is nowhere else to go), so the cap orders
    # the fallbacks instead of dropping requests.
    if inflight_cap:
        head, rest = ordered[:1], ordered[1:]
        ordered = head + [c for c in rest if not c.over_cap] + [c for c in rest if c.over_cap]
    # A key that is cooling down or out of quota is not removed: when everything else fails it is still better to
    # try it than to tell the student nothing. It just goes last.
    return [c for c in ordered if not c.skipped] + [c for c in ordered if c.skipped]


def _day_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def today_usage(db, label: str) -> tuple[int, int]:
    from sqlalchemy import func, select
    from ..models import AiCallLog
    r = db.execute(select(func.count(), func.coalesce(func.sum(AiCallLog.tokens), 0)).where(
        AiCallLog.provider == label, AiCallLog.ok.is_(True), AiCallLog.created_at >= _day_start())).one()
    return int(r[0]), int(r[1])


def record_call(*, task: str, cand: Candidate, ms: int, error: str, tokens_in: int, tokens_out: int, cost: float,
                lane: str, difficulty: str, attempt: int, raced: bool, user_id: int | None) -> None:
    """One row per attempt, in its own session: a student's rolled-back transaction must not erase the usage."""
    from ..core.db import new_session
    from ..models import AiCallLog
    s = new_session()
    try:
        s.add(AiCallLog(task=task, provider=cand.label, model=cand.model, ms=ms, ok=not error, error=error,
                        tokens=int(tokens_in or 0) + int(tokens_out or 0), tokens_in=int(tokens_in or 0),
                        tokens_out=int(tokens_out or 0), cost_usd=float(cost or 0.0), lane=lane,
                        difficulty=difficulty, attempt=attempt, raced=raced, user_id=user_id, provider_id=cand.row_id))
        s.commit()
    except Exception:  # noqa: BLE001 - logging must never break a student request
        s.rollback()
    finally:
        s.close()


def admin_note(code: str, label: str, detail: str) -> None:
    """A system-level problem for the admin's problem log (no student attached): one open row per provider+code."""
    from ..core.db import new_session
    from ..core.errorlog import log_error
    s = new_session()
    try:
        log_error(s, None, "provider", f"{code}:{label}"[:60], detail)
        s.commit()
    except Exception:  # noqa: BLE001
        s.rollback()
    finally:
        s.close()


def _until_quota_reset(now: datetime | None = None) -> timedelta:
    """How long until a provider's daily allowance resets: the next 00:00 UTC, plus five minutes of slack."""
    now = now or datetime.now(timezone.utc)
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return min(nxt - now, timedelta(hours=24))


def cooldown(cand: Candidate, delta: timedelta, reason: str = "") -> None:
    from ..core.db import new_session
    from ..models import AiProviderRow
    if not cand.row_id:
        return
    s = new_session()
    try:
        row = s.get(AiProviderRow, cand.row_id)
        if row:
            row.cooldown_until = datetime.now(timezone.utc) + delta
            row.cooldown_reason = reason
            s.commit()
    except Exception:  # noqa: BLE001
        s.rollback()
    finally:
        s.close()


def warn_at_80(cand: Candidate) -> None:
    """After a good call: tell the admin when this key reached 80% of the daily limit they entered."""
    if not (cand.daily_requests or cand.daily_tokens):
        return
    from ..core.db import new_session
    s = new_session()
    try:
        n, tok = today_usage(s, cand.label)
    finally:
        s.close()
    if (cand.daily_requests and n >= WARN_AT * cand.daily_requests) or (cand.daily_tokens and tok >= WARN_AT * cand.daily_tokens):
        admin_note("quota_80", cand.label,
                   f"provider {cand.label} is at {n}/{cand.daily_requests or '-'} requests and {tok}/{cand.daily_tokens or '-'} tokens today (80% warning)")


class Router:
    """Drop-in replacement for the old fallback chain: same ``generate``/``transcribe`` surface, smarter inside."""

    def __init__(self, task: str, candidates: list[Candidate], *, skip: set[str] | None = None, difficulty: str | None = None,
                 user_id: int | None = None, race_ms: int = 0, retry_transient: int = 1, max_parallel: int = 4,
                 light_chars: int = 2500, heavy_chars: int = 12000, pinned: bool = True, board: health.Board | None = None,
                 max_inflight_per_key: int = 0, priors: dict[str, dict] | None = None, distribute: bool = False):
        self.task = task
        self.lane = lanes.lane_of(task)
        self.difficulty = difficulty or lanes.STANDARD
        self.user_id = user_id
        self.race_ms = max(0, int(race_ms or 0))
        self.retry_transient = max(0, int(retry_transient or 0))
        self.max_parallel = max(1, int(max_parallel or 1))
        self.light_chars = max(0, int(light_chars or 0))
        self.heavy_chars = max(0, int(heavy_chars or 0))
        self.board = board or health.BOARD
        self.timeout = lanes.timeout_seconds(task)   # one hung key must not hold a waiting student for two minutes
        self.inflight_cap = max(0, int(max_inflight_per_key or 0))
        self.priors = priors or {}   # the database's view of each key, for a process that has no samples of its own
        for c in candidates:
            if skip and c.label in skip:
                c.skipped = True
        self.pinned = pinned
        self.distribute = bool(distribute)
        self.candidates = order(candidates, self.difficulty, self.board, pinned, inflight_cap=self.inflight_cap,
                                priors=self.priors, distribute=self.distribute)
        first = self.candidates[0] if self.candidates else None
        self.primary = first.provider if first else None
        self.name = getattr(self.primary, "name", "") if first else ""
        self.model = getattr(self.primary, "model", "") if first else ""
        self.used = self.name
        self.served: Candidate | None = None   # the key that actually produced the last answer (not always the primary)
        self.raced = False

    # ---- planning -------------------------------------------------------------------------------------------
    def refine(self, prompt: str, override: str | None = None, light_chars: int = 2500, heavy_chars: int = 12000) -> "Router":
        """Called once the prompt exists: the real difficulty of this request, then the chain is re-ordered for it."""
        d = lanes.difficulty_of(self.task, prompt, light_chars, heavy_chars, override)
        if d != self.difficulty:
            self.difficulty = d
            self.candidates = order(self.candidates, d, self.board, self.pinned, inflight_cap=self.inflight_cap,
                                    priors=self.priors)
        return self

    def may_race(self) -> bool:
        if self.race_ms <= 0 or len(self.candidates) < 2 or getattr(_local, "no_race", False):
            return False
        return lanes.lane(self.task).race

    def plan(self) -> list[dict]:
        """What the admin sees: the order this request would use, and why."""
        return [{"provider": c.label, "tier": c.tier, "score": round(c.score, 3), "skipped": c.skipped,
                 "inflight": c.inflight, "over_cap": c.over_cap} for c in self.candidates]

    # ---- execution ------------------------------------------------------------------------------------------
    def generate(self, system: str, prompt: str, json_mode: bool = False) -> GenResult:
        self.refine(prompt, light_chars=self.light_chars, heavy_chars=self.heavy_chars)
        return self._run("generate", (system, prompt, json_mode), {})

    def transcribe(self, audio: bytes, mime: str) -> GenResult:
        return self._run("transcribe", (audio, mime), {})

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        """What this call costs in money: zero when the key that served it is free (see Candidate.free)."""
        cand = self.served
        if cand is not None:
            if cand.free:
                return 0.0
            try:
                return cand.provider.estimate_cost(tokens_in, tokens_out, audio)
            except Exception:  # noqa: BLE001
                return 0.0
        # Before the call nobody knows which key will serve, so money is reserved only when nothing free could serve it.
        # A chain with a working free key reserves nothing: a free answer must never fill a student's money cap, which
        # is exactly what happened in production on 2026-12-09 (a free student was blocked after ~30 questions).
        if any(c.free and not c.skipped and c.quality > 0 for c in self.candidates):
            return 0.0
        provider = self.primary
        try:
            return provider.estimate_cost(tokens_in, tokens_out, audio) if provider else 0.0
        except Exception:  # noqa: BLE001
            return 0.0

    def parallel(self, items, fn, workers: int | None = None) -> list:
        """Runs ``fn(item)`` for every item in parallel, bounded, and returns the results in input order.

        Independent work (the parts of one lecture, several questions) should not wait in a queue behind itself.
        Workers inside this map do not start their own races: the parallelism is already here.
        """
        items = list(items)
        if not items:
            return []
        w = min(workers or self.max_parallel, len(items))
        w = max(1, min(w, self.max_parallel * max(1, len(self.candidates))))
        prev = getattr(_local, "no_race", False)
        _local.no_race = True
        try:
            with ThreadPoolExecutor(max_workers=w, thread_name_prefix="ai-map") as ex:
                futures = [ex.submit(fn, item) for item in items]
                return [f.result() for f in futures]
        finally:
            _local.no_race = prev

    # ---- internals ------------------------------------------------------------------------------------------
    def _run(self, fn: str, args: tuple, kwargs: dict) -> GenResult:
        if not self.candidates:
            raise ProviderError("no_provider")
        self.raced = False
        try:
            if self.may_race():
                try:
                    return self._race(fn, args, kwargs)
                except (ProviderError, TransientProviderError) as e:
                    # The race reached its end: when the second key never started only the leader is spent, so the
                    # chain continues from the second key; otherwise both are spent and it continues after them.
                    rest = self.candidates[2:] if self.raced else self.candidates[1:]
                    if not rest:
                        raise
                    return self._chain(rest, fn, args, kwargs, last=e)
            return self._chain(self.candidates, fn, args, kwargs)
        except (ProviderError, TransientProviderError) as e:
            # One note per task, not one per key: the admin needs to know the service ran out of working keys.
            if len(self.candidates) > 1:
                admin_note("all_providers_failed", self.task or "ai",
                           f"every configured provider failed for task {self.task or '-'}; last error {type(e).__name__}: {e}")
            raise

    def _chain(self, cands: list[Candidate], fn: str, args: tuple, kwargs: dict, last: Exception | None = None) -> GenResult:
        for cand in cands:
            attempt = 0
            while True:
                attempt += 1
                try:
                    r = self._attempt(cand, fn, args, kwargs, attempt, raced=False)
                except (ProviderError, TransientProviderError) as e:
                    last = e
                    # The cooling-down decision is made in _attempt, where the failure is recorded, so a key that fails
                    # on either side of a race is cooled down exactly the same way.
                    if isinstance(e, TransientProviderError) and str(e) != "http_429" and attempt <= self.retry_transient:
                        continue          # the same key, once more: a dropped connection is not a dead provider
                    break
                self.used = cand.label
                self.served = cand
                return r
        assert last is not None, "no provider was tried"
        raise last

    def _race(self, fn: str, args: tuple, kwargs: dict) -> GenResult:
        """Two keys, one prompt, first good answer wins. The losing call is still counted: it really was spent."""
        head, second = self.candidates[0], self.candidates[1]
        ex = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai-race")
        try:
            f1 = ex.submit(self._attempt, head, fn, args, kwargs, 1, True)
            try:
                r = f1.result(timeout=self.race_ms / 1000.0)
                self.used = head.label
                return r
            except FuturesTimeout:
                pass                       # still thinking: start the second key on the same prompt
            except (ProviderError, TransientProviderError):
                raise                      # the leader failed quickly: the normal chain takes over
            _count("started")
            self.raced = True
            f2 = ex.submit(self._attempt, second, fn, args, kwargs, 1, True)
            last: Exception | None = None
            for f in as_completed([f1, f2]):          # completion order: the first good answer is the answer
                try:
                    r = f.result()
                except (ProviderError, TransientProviderError) as e:
                    last = e
                    continue
                cand = head if f is f1 else second
                _count("first_won" if f is f1 else "second_won")
                self.used = cand.label
                self.served = cand
                return r
            assert last is not None
            raise last
        finally:
            ex.shutdown(wait=False)

    def _attempt(self, cand: Candidate, fn: str, args: tuple, kwargs: dict, attempt: int, raced: bool) -> GenResult:
        t0 = time.monotonic()
        self.board.start(cand.label)
        error, tokens_in, tokens_out, cost = "", 0, 0, 0.0
        try:
            kw = dict(kwargs)
            if self.timeout and _accepts_timeout(cand.provider, fn):
                kw["timeout"] = self.timeout
            r = getattr(cand.provider, fn)(*args, **kw)
            tokens_in = int(getattr(r, "tokens_in", 0) or 0)
            tokens_out = int(getattr(r, "tokens_out", 0) or 0)
            try:
                cost = 0.0 if cand.free else float(cand.provider.estimate_cost(tokens_in, tokens_out, audio=(fn == "transcribe")))
            except Exception:  # noqa: BLE001
                cost = 0.0
            return r
        except Exception as e:  # noqa: BLE001 - the class name is what gets logged, then it is re-raised
            error = type(e).__name__[:40]
            self._cool_down_after(cand, e)
            raise
        finally:
            ms = int((time.monotonic() - t0) * 1000)
            self.board.finish(cand.label)
            if error:
                self.board.fail(cand.label, error)
            else:
                self.board.ok(cand.label, ms)
            record_call(task=self.task, cand=cand, ms=ms, error=error, tokens_in=tokens_in, tokens_out=tokens_out,
                        cost=cost, lane=self.lane, difficulty=self.difficulty, attempt=attempt, raced=raced,
                        user_id=self.user_id)
            if not error and fn == "generate":
                try:
                    warn_at_80(cand)          # after the row is written, so this call counts: the admin hears at 80%
                except Exception:  # noqa: BLE001 - a warning must never break an answer
                    pass

    @staticmethod
    def _cool_down_after(cand: Candidate, err: Exception) -> None:
        """A 429 is a rate limit or a spent quota (skip the key for as long as the provider asked), 401/403 a rejected key
        (skip it longer). Both are recorded for the admin. Anything else is left to the retry/failover logic."""
        msg = str(err)
        try:
            if msg == "http_429":
                asked = getattr(err, "retry_after", None)
                wait = timedelta(seconds=min(max(float(asked), 5.0), 6 * 3600)) if asked else COOLDOWN_QUOTA
                cooldown(cand, wait, "rate_limited")
                minutes = round(wait.total_seconds() / 60, 1)
                admin_note("quota_out", cand.label,
                           f"{cand.label} returned http_429 (limit reached); skipped for {minutes} minutes "
                           f"({'the wait it asked for' if asked else 'no retry-after header, default'}), requests moved to the next provider")
            elif msg == "quota_exhausted":
                # A spent daily allowance, not a rate limit: no retry now can help, so the key is skipped until the
                # provider's own reset (Workers AI resets its 10,000 neurons at 00:00 UTC).
                wait = _until_quota_reset()
                cooldown(cand, wait, "quota_exhausted")
                admin_note("quota_spent", cand.label,
                           f"{cand.label} reported a spent allowance (quota_exhausted); skipped for "
                           f"{round(wait.total_seconds() / 3600, 1)} hours until the provider resets, requests moved to the next provider")
            elif msg in ("http_401", "http_403"):
                cooldown(cand, COOLDOWN_AUTH, "key_rejected")
                admin_note("key_rejected", cand.label, f"{cand.label} rejected the key ({msg}); skipped for 30 minutes")
        except Exception:  # noqa: BLE001 - bookkeeping must never change the failure the caller sees
            pass
