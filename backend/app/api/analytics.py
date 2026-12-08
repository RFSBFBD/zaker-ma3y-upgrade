"""Page analytics: what visitors actually did, for the admin.

Two halves, and the split is the whole point:

* ``POST /api/track`` is public and anonymous. The browser sends a random visitor id it made itself, a random
  session id, the path, the referrer and the campaign tags, plus a coarse device label. It never sends content,
  keystrokes, the phone number or the IP; the server stores no IP either, only a coarse device/browser word.
  The account id is attached server-side when the request happens to carry a valid session cookie, so a
  signed-in student's pages are linked to their account without the browser ever naming it.
* ``GET /api/admin/analytics`` is admin-only and answers the four questions Mohamed asked: who came, with what
  (source/campaign/device/language), how far they got (the funnel), and what they did (named events + pages).

Nothing here changes what a student sees, and a tracking failure must never break a page: the browser side
swallows its own errors, and this endpoint answers 204 even when it stores nothing.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.security import rate_limit
from ..identity.service import resolve_session
from ..models import PageEvent, User
from .deps import COOKIE, admin_user, client_ip, get_db

router = APIRouter(prefix="/api")

KINDS = {"pageview", "event"}
# The funnel, in order. A step counts a visitor once, however many times they hit it.
FUNNEL = [
    ("landing", "شاف اللاندنج"),
    ("account", "فتح صفحة الحساب"),
    ("signed_up", "أنشأ حساب"),
    ("logged_in", "دخل بحسابه"),
    ("home", "وصل للرئيسية"),
    ("lecture", "فتح محاضرة"),
]


class TrackEvent(BaseModel):
    visitor_id: str = Field(min_length=8, max_length=40)
    session_id: str = Field("", max_length=40)
    kind: str = Field("pageview", max_length=12)
    name: str = Field("", max_length=60)
    path: str = Field("", max_length=300)
    referrer: str = Field("", max_length=300)
    utm_source: str = Field("", max_length=80)
    utm_medium: str = Field("", max_length=80)
    utm_campaign: str = Field("", max_length=120)
    device: str = Field("", max_length=10)
    lang: str = Field("", max_length=5)
    mode: str = Field("", max_length=8)
    ms: int = Field(0, ge=0, le=86_400_000)


class TrackBody(BaseModel):
    events: list[TrackEvent] = Field(default_factory=list, max_length=25)


def _clip(v: str, n: int) -> str:
    return (v or "").strip()[:n]


@router.post("/track", status_code=204)
def track(body: TrackBody, request: Request, db: Session = Depends(get_db)) -> None:
    """Accepts a small batch. 204 even when the batch is empty or throttled: analytics must never surface as an error."""
    if not body.events:
        return
    ip = client_ip(request)
    # Two ceilings: a burst cap so one page cannot hammer the endpoint in a single minute, and the hourly ceiling.
    if not rate_limit(db, f"track:{ip}", 60, 60):
        db.commit()
        return
    if not rate_limit(db, f"trackh:{ip}", 240, 3600):
        db.commit()
        return
    got = resolve_session(db, request.cookies.get(COOKIE))
    user_id = got[0].id if got else None
    for e in body.events:
        kind = e.kind if e.kind in KINDS else "pageview"
        db.add(PageEvent(
            visitor_id=_clip(e.visitor_id, 40),
            session_id=_clip(e.session_id, 40),
            user_id=user_id,
            kind=kind,
            name=_clip(e.name, 60) if kind == "event" else "",
            path=_clip(e.path, 300),
            referrer=_clip(e.referrer, 300),
            utm_source=_clip(e.utm_source, 80),
            utm_medium=_clip(e.utm_medium, 80),
            utm_campaign=_clip(e.utm_campaign, 120),
            device=_clip(e.device, 10),
            lang=_clip(e.lang, 5),
            mode=_clip(e.mode, 8),
            ms=int(e.ms),
        ))
    db.commit()


def _step(rows: list[tuple[str, str, int | None, str]], step: str) -> set[str]:
    """Visitors that reached one funnel step, from the already-loaded (path, name, user, visitor) rows.

    A visitor is the account once someone signs in, and the browser's anonymous id before that, so the same
    person is not counted twice across the landing and the account page.
    """
    out: set[str] = set()
    for path, name, user_id, visitor_id in rows:
        key = f"u{user_id}" if user_id else (visitor_id or None)
        hit = False
        if step == "landing":
            hit = path in ("/", "")
        elif step == "account":
            hit = path in ("/signup", "/login", "/forgot-password")
        elif step == "signed_up":
            hit = name == "signup_done"
        elif step == "logged_in":
            hit = name == "login_done"
        elif step == "home":
            hit = path.startswith("/الرئيسية") or path == "/app"
        elif step == "lecture":
            hit = path.startswith("/محاضرة")
        if hit and key:
            out.add(key)
    return out


@router.get("/admin/analytics")
def analytics(days: int = 14, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    days = max(1, min(int(days or 14), 90))
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(
        select(PageEvent.path, PageEvent.name, PageEvent.user_id, PageEvent.visitor_id, PageEvent.created_at,
               PageEvent.referrer, PageEvent.utm_source, PageEvent.utm_campaign, PageEvent.device,
               PageEvent.lang, PageEvent.mode, PageEvent.kind)
        .where(PageEvent.created_at >= since)
    ).all()
    if not rows:
        return {"days": days, "totals": {"visitors": 0, "sessions": 0, "pageviews": 0, "events": 0},
                "funnel": [{"id": i, "label": l, "visitors": 0} for i, l in FUNNEL],
                "top_paths": [], "sources": [], "devices": [], "languages": [], "modes": [],
                "daily": [], "recent": []}

    def bump(d: dict[str, int], k: str) -> None:
        if k:
            d[k] = d.get(k, 0) + 1

    visitors, pageviews, events = set(), 0, 0
    paths: dict[str, int] = {}
    sources: dict[str, int] = {}
    devices: dict[str, int] = {}
    langs: dict[str, int] = {}
    modes: dict[str, int] = {}
    daily: dict[str, set[str]] = {}
    sessions: set[str] = set()
    triples: list[tuple[str, str, int | None, str]] = []
    for path, name, user_id, visitor_id, created_at, referrer, usrc, ucamp, device, lang, mode, kind in rows:
        visitors.add(visitor_id)
        triples.append((path or "", name or "", user_id, visitor_id))
        daily.setdefault(created_at.date().isoformat(), set()).add(visitor_id)
        if kind == "event":
            events += 1
        else:
            pageviews += 1
            bump(paths, path or "")
        bump(devices, device or "")
        bump(langs, lang or "")
        bump(modes, mode or "")
        src = (usrc or "").strip() or ((referrer or "").split("/")[2] if "://" in (referrer or "") else (referrer or ""))
        bump(sources, src or "direct")
        if ucamp:
            bump(sources, ucamp)
    # sessions come from a second small read: the visitor+time pairs are enough to count distinct visits cheaply
    session_rows = db.execute(
        select(PageEvent.session_id).where(PageEvent.created_at >= since, PageEvent.session_id != "").distinct()
    ).scalars().all()
    sessions.update(s for s in session_rows if s)

    def top(d: dict[str, int], n: int) -> list[dict]:
        return [{"key": k, "count": v} for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:n]]

    reached = {step: len(_step(triples, step)) for step, _ in FUNNEL}
    return {
        "days": days,
        "totals": {"visitors": len(visitors), "sessions": len(sessions), "pageviews": pageviews, "events": events},
        "funnel": [{"id": step, "label": label, "visitors": reached[step]} for step, label in FUNNEL],
        "top_paths": top(paths, 15),
        "sources": top(sources, 10),
        "devices": top(devices, 5),
        "languages": top(langs, 5),
        "modes": top(modes, 5),
        "daily": [{"day": d, "visitors": len(v)} for d, v in sorted(daily.items())],
        "recent": _recent(db, since),
    }


def _recent(db: Session, since: datetime, limit: int = 30) -> list[dict]:
    """The last visitors with what they did: first/last seen, how many pages, where they ended up, and the account if any."""
    sub = (
        select(PageEvent.visitor_id, func.min(PageEvent.created_at).label("first_at"),
               func.max(PageEvent.created_at).label("last_at"), func.count().label("n"),
               func.max(PageEvent.user_id).label("user_id"))
        .where(PageEvent.created_at >= since)
        .group_by(PageEvent.visitor_id)
        .order_by(func.max(PageEvent.created_at).desc())
        .limit(limit)
        .subquery()
    )
    out = []
    for visitor_id, first_at, last_at, n, user_id in db.execute(select(sub)).all():
        last_path = db.scalar(
            select(PageEvent.path).where(PageEvent.visitor_id == visitor_id).order_by(PageEvent.created_at.desc()).limit(1)
        )
        name = phone = None
        if user_id:
            u = db.get(User, user_id)
            if u:
                name, phone = u.name, u.phone
        out.append({"visitor": visitor_id[:10], "first_at": first_at.isoformat(), "last_at": last_at.isoformat(),
                    "events": int(n), "last_path": last_path or "", "account": name, "phone": phone})
    return out
