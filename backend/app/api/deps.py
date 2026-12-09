from __future__ import annotations
import hmac
import ipaddress
from typing import Iterator
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import new_session
from ..identity.service import resolve_session
from ..models import SessionRow, User

COOKIE = "sid"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def get_db() -> Iterator[Session]:
    s = new_session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def _peer_is_proxy(host: str) -> bool:
    """True when the socket peer is one of the configured proxy networks (Cloudflare, the bundled nginx, loopback)."""
    try:
        ip = ipaddress.ip_address((host or "").split("%")[0])
    except ValueError:
        return False
    for raw in get_settings().trusted_proxy_cidrs.split(","):
        cidr = raw.strip()
        if not cidr:
            continue
        try:
            if ip in ipaddress.ip_network(cidr, strict=False):
                return True
        except ValueError:
            continue
    return False


def _proxy_secret_ok(request: Request) -> bool:
    """True when the caller proved it is our Pages bridge: a shared secret in constant time."""
    secret = get_settings().proxy_secret or ""
    sent = request.headers.get("x-proxy-secret") or ""
    return bool(secret) and hmac.compare_digest(sent, secret)


def _clean_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address((value or "").strip().split("%")[0]))
    except ValueError:
        return None


def client_ip(request: Request) -> str:
    """The real client address.

    Behind Cloudflare -> Render (and behind the bundled nginx locally) the socket peer is a proxy, so every
    IP-based rate limit would be shared by all students: one busy hour of logins locks everybody out and one
    attacker can trip it. Cloudflare writes CF-Connecting-IP for the original client and our Pages bridge
    overwrites X-Forwarded-For from it, so both are read only when MSP_TRUST_PROXY is on AND the socket peer is
    a known proxy network. The peer check is what stops a direct hit on the public Render URL from choosing its
    own rate-limit key by sending a forged CF-Connecting-IP. Otherwise the socket peer is the answer.
    """
    peer = request.client.host if request.client else ""
    # The bridge names the student's address in x-client-ip and proves itself with a shared secret. This is
    # the only path that survives Cloudflare rewriting cf-connecting-ip to the worker's own egress address:
    # without it every student of the Pages site would share one rate-limit key. A direct caller cannot use
    # it, because it cannot produce the secret.
    if _proxy_secret_ok(request):
        claimed = _clean_ip(request.headers.get("x-client-ip") or "")
        if claimed:
            return claimed[:64]
    if get_settings().trust_proxy and peer and _peer_is_proxy(peer):
        cf = (request.headers.get("cf-connecting-ip") or "").strip()
        if cf:
            return cf[:64]
        xff = request.headers.get("x-forwarded-for", "")
        last = xff.split(",")[-1].strip()
        if last:
            return last[:64]
    return peer or "unknown"


def current(request: Request, db: Session = Depends(get_db)) -> tuple[User, SessionRow]:
    got = resolve_session(db, request.cookies.get(COOKIE))
    if not got:
        raise HTTPException(401, "unauthenticated")
    user, sess = got
    if request.method in UNSAFE:
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent, sess.csrf):
            raise HTTPException(403, "csrf")
    return user, sess


def current_user(c: tuple[User, SessionRow] = Depends(current)) -> User:
    return c[0]


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin_only")
    return user


def check_origin(request: Request) -> None:
    """Login/signup have no session yet, so they get a same-origin check instead of a CSRF token."""
    origin = request.headers.get("origin")
    if origin is None:
        return
    allowed = {o.strip() for o in get_settings().cors_origins.split(",") if o.strip()}
    host = request.headers.get("host", "")
    if origin not in allowed and not origin.endswith("//" + host):
        raise HTTPException(403, "bad_origin")
