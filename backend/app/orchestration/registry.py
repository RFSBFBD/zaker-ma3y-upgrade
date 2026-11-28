"""Builds the provider for a task from the admin's DB configuration (encrypted keys), with primary -> fallback."""
from __future__ import annotations
import time
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import secrets
from ..core.config import DEFAULT_SETTINGS
from ..models import AiProviderRow, AiRoute
from .provider import AiProvider, CloudflareProvider, GeminiProvider, OpenAICompatProvider, GenResult, ProviderError, TransientProviderError, get_provider

client_factory = lambda: None   # tests replace this with a mocked httpx.Client; None means the adapter makes its own


class UnsupportedKind(Exception):
    pass


def build(row: AiProviderRow, model: str = "") -> AiProvider:
    """Decrypts the key only here, in memory, for the lifetime of one provider object. Never logged or returned."""
    key = secrets.decrypt(row.key_enc) if row.key_enc else ""
    if not key:
        raise ProviderError("no_key")
    m = model or row.model
    c = client_factory()
    if row.kind == "gemini":
        return GeminiProvider(key, m or "gemini-3.1-flash-lite", c)
    if row.kind == "cloudflare":
        return CloudflareProvider(key, row.account_id, m or "@cf/openai/gpt-oss-120b", c)
    if row.kind == "openai_compat":
        try:
            return OpenAICompatProvider(key, row.base_url, m, c)
        except ValueError as e:
            raise ProviderError(str(e)) from e
    raise UnsupportedKind(row.kind)


def _log(task: str, p: AiProvider, ms: int, err: str) -> None:
    from ..core.db import new_session
    from ..models import AiCallLog
    s = new_session()   # own session: the record survives even when the caller's transaction is rolled back
    try:
        s.add(AiCallLog(task=task, provider=p.name, model=p.model, ms=ms, ok=not err, error=err)); s.commit()
    except Exception:  # noqa: BLE001 - logging must never break a student request
        s.rollback()
    finally:
        s.close()


class FallbackProvider:
    """Tries the primary; on a provider failure tries the fallback once. Reports which one answered."""
    def __init__(self, primary: AiProvider, fallback: AiProvider | None, task: str = ""):
        self.primary, self.fallback, self.task = primary, fallback, task
        self.name, self.model, self.used = primary.name, primary.model, primary.name

    def _call(self, p: AiProvider, fn: str, *a, **k) -> GenResult:
        t0, err = time.monotonic(), ""
        try:
            return getattr(p, fn)(*a, **k)
        except Exception as e:  # noqa: BLE001 - logged by class name only, then re-raised
            err = type(e).__name__[:40]
            raise
        finally:
            _log(self.task, p, int((time.monotonic() - t0) * 1000), err)

    def _go(self, fn: str, *a, **k) -> GenResult:
        try:
            r = self._call(self.primary, fn, *a, **k); self.used = self.primary.name; return r
        except (ProviderError, TransientProviderError):
            if not self.fallback:
                raise
            r = self._call(self.fallback, fn, *a, **k); self.used = self.fallback.name; return r

    def generate(self, system: str, prompt: str, json_mode: bool = False) -> GenResult:
        return self._go("generate", system, prompt, json_mode)

    def transcribe(self, audio: bytes, mime: str) -> GenResult:
        return self._go("transcribe", audio, mime)

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        return self.primary.estimate_cost(tokens_in, tokens_out, audio)


def resolve(db: Session, task: str, env=None) -> AiProvider | None:
    """DB-configured providers win. With none configured the old environment provider is used. None = 'AI not connected'."""
    from ..core.settings_store import get_setting
    if f"ai_off_{task}" in DEFAULT_SETTINGS and get_setting(db, f"ai_off_{task}") == "1":
        return None   # this service is switched off by the admin: the student sees the normal "AI not connected" state
    rows = {r.role: r for r in db.scalars(select(AiProviderRow).where(AiProviderRow.enabled.is_(True), AiProviderRow.role != "none"))}
    if not rows:
        return (env or get_provider)()
    route = db.get(AiRoute, task)
    routed = db.get(AiProviderRow, route.provider_id) if route and route.provider_id else None
    first = routed if routed and routed.enabled else rows.get("primary") or rows.get("fallback")
    if not first:
        return None
    model = route.model if route and routed and routed.id == first.id else ""
    try:
        prim = build(first, model)
    except (ProviderError, UnsupportedKind, secrets.SecretsUnavailable):
        return None
    other = rows.get("fallback") if first.role != "fallback" else None
    try:
        fb = build(other) if other and other.id != first.id else None
    except (ProviderError, UnsupportedKind, secrets.SecretsUnavailable):
        fb = None
    return FallbackProvider(prim, fb, task)
