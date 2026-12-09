"""Web Push (free, standard). The server holds a VAPID key pair: the private half is encrypted at rest with MSP_SECRET_KEY and never returned.
A push carries only a short generic text (never lecture or chat content). Delivery needs HTTPS and a real device: only the server side is
unit-tested here with a fake sender."""
from __future__ import annotations
import base64
import json
import logging
import threading
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import secrets
from ..models import PushSub, Setting


def get_setting(db: Session, key: str) -> str:
    r = db.get(Setting, key)   # own keys: kept out of the admin settings list on purpose
    return r.value if r else ""


def set_setting(db: Session, key: str, value: str) -> None:
    r = db.get(Setting, key)
    if r:
        r.value = value
    else:
        db.add(Setting(key=key, value=value))

log = logging.getLogger("push")
# Only the real push services may be a subscription endpoint: the server will POST to this URL, so an arbitrary host would be an SSRF hole.
ALLOWED_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com", "push.apple.com", "web.push.apple.com")
synchronous = False   # tests set True; in production the send runs in a background thread so a slow push service never delays a request


def endpoint_allowed(url: str) -> bool:
    u = urlparse(url)
    h = (u.hostname or "").lower()
    return u.scheme == "https" and any(h == a or h.endswith("." + a) for a in ALLOWED_HOSTS) and len(url) <= 600


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def ensure_keys(db: Session) -> str | None:
    """Public key (url-safe base64, uncompressed point) for the browser; creates the pair on first use. None when keys cannot be stored."""
    pub = get_setting(db, "vapid_public")
    if pub:
        return pub
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        k = ec.generate_private_key(ec.SECP256R1())
        raw_priv = k.private_numbers().private_value.to_bytes(32, "big")
        raw_pub = k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        set_setting(db, "vapid_private_enc", secrets.encrypt(_b64(raw_priv)))
        set_setting(db, "vapid_public", _b64(raw_pub))
        db.flush()
        return _b64(raw_pub)
    except secrets.SecretsUnavailable:
        return None


def _real_sender(sub: dict, payload: str, vapid_private_b64: str, contact: str) -> None:
    from pywebpush import webpush
    from py_vapid import Vapid
    v = Vapid.from_raw(vapid_private_b64.encode())
    webpush(subscription_info=sub, data=payload, vapid_private_key=v, vapid_claims={"sub": contact}, ttl=3600, timeout=10)


sender = _real_sender   # tests replace this


def push_user(db: Session, user_id: int, title: str, body: str, url: str = "/") -> int:
    """Send to every device of one student. Returns how many devices were tried. Never raises: a push must not break the request that caused it."""
    try:
        subs = list(db.scalars(select(PushSub).where(PushSub.user_id == user_id)))
        if not subs:
            return 0
        enc = get_setting(db, "vapid_private_enc")
        if not enc:
            return 0
        priv = secrets.decrypt(enc)
        contact = "mailto:" + (get_setting(db, "push_contact") or "admin@example.com")
        payload = json.dumps({"title": title[:80], "body": body[:200], "url": url if url.startswith("/") else "/"}, ensure_ascii=False)
        jobs = [({"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}}, s.id) for s in subs]
    except Exception:  # noqa: BLE001
        log.exception("push prepare failed")
        return 0

    def run() -> None:
        from ..core.db import new_session
        dead: list[int] = []
        for sub, sid in jobs:
            try:
                sender(sub, payload, priv, contact)
            except Exception as e:  # noqa: BLE001
                code = getattr(getattr(e, "response", None), "status_code", None)
                if code in (404, 410):
                    dead.append(sid)     # the device unsubscribed or the subscription expired: forget it
                else:
                    log.warning("push failed: %s", type(e).__name__)
        if dead:
            s = new_session()
            try:
                for sid in dead:
                    row = s.get(PushSub, sid)
                    if row:
                        s.delete(row)
                s.commit()
            finally:
                s.close()
    if synchronous:
        run()
    else:
        threading.Thread(target=run, daemon=True).start()
    return len(jobs)
