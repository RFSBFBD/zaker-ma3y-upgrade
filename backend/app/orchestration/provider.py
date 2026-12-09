"""The only module that talks to an external model. Everything reaches it through the budget gate."""
from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse
import ipaddress
import httpx

from ..core.config import get_settings


class TransientProviderError(Exception):
    """Rate limit or server error: safe to retry once."""


class ProviderError(Exception):
    pass


class RateLimited(TransientProviderError):
    """HTTP 429, with the wait the provider itself asked for.

    A flat 15-minute bench for every 429 threw away working keys: a free tier of 20 requests a minute went out of service
    for a quarter of an hour after one busy second. ``retry_after`` is what the provider named (seconds), or None when it
    said nothing; the router benches the key for that, clamped, instead of guessing."""

    def __init__(self, message: str = "http_429", retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def _retry_after(r: httpx.Response) -> float | None:
    """Seconds the provider asked us to wait: ``Retry-After`` (seconds, or an HTTP date) or the OpenAI-style
    ``x-ratelimit-reset-requests`` / ``x-ratelimit-reset-tokens`` ("1s", "6m0s", "1h2m3s"). None when it says nothing."""
    raw = (r.headers.get("retry-after") or "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
        try:
            from email.utils import parsedate_to_datetime
            from datetime import datetime, timezone
            when = parsedate_to_datetime(raw)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError):
            pass
    for h in ("x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        raw = (r.headers.get(h) or "").strip()
        if not raw:
            continue
        import re
        total, matched = 0.0, False
        for num, unit in re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", raw):
            matched = True
            total += float(num) * {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}[unit]
        if matched:
            return total
    return None


# What a spent allowance looks like in a response body. Only the provider's own words decide between "slow down"
# (a per-minute rate limit, which gets a RateLimited and a bench for the wait it asked for) and "the allowance for today
# is gone" (which no retry now can fix, and which the student must hear as its own message).
# Honest limit: Workers AI's exact body for a spent neuron allowance has not been observed live; these are the phrasings
# its own documentation and error pages use, matched case-insensitively on the body.
_QUOTA_WORDS = ("neuron", "free allocation", "daily limit", "daily quota", "quota exceeded", "exceeded your quota",
                "insufficient quota", "out of quota", "no remaining quota", "quota exhausted")


def _quota_hit(r: httpx.Response) -> bool:
    """A 429 whose body says the allowance is spent, not "you are going too fast"."""
    try:
        body = (r.text or "").lower()
    except Exception:  # noqa: BLE001 - an unreadable body is not evidence of a spent quota
        return False
    return any(w in body for w in _QUOTA_WORDS)


class QuotaExhausted(ProviderError):
    """HTTP 429 whose body says the allowance for today is spent (Workers AI's 10,000 neurons, a free daily quota).

    Not transient: retrying now, or switching model on the same account, changes nothing until the provider resets.
    Not a fault either, so it gets its own reason all the way to the student instead of the generic "busy" line.
    It is a ProviderError, so the router moves to the next key at once without retrying this one."""


class InsufficientCredit(ProviderError):
    """The provider's account is out of credit (HTTP 402).

    Not a transient fault and not a model fault: retrying, or trying another model on the same key, changes nothing.
    It stops the chain at once and is reported as its own reason, so the admin sees "out of credit" instead of a fault
    that looks like a network blip (a real OpenRouter balance hit zero on 2026-12-09 and every call surfaced as
    provider_error after a wasted retry and a wasted model switch)."""


def _to(timeout: float | None) -> dict:
    """httpx reads timeout=None as "wait forever", so the argument is passed only when a timeout was asked for."""
    return {"timeout": timeout} if timeout else {}


@dataclass
class GenResult:
    text: str
    tokens_in: int
    tokens_out: int


class AiProvider(Protocol):
    name: str
    model: str

    def generate(self, system: str, prompt: str, json_mode: bool = False, timeout: float | None = None) -> GenResult: ...
    def transcribe(self, audio: bytes, mime: str, timeout: float | None = None) -> GenResult: ...
    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float: ...


# USD per 1M tokens, paid tier, from https://ai.google.dev/gemini-api/docs/pricing (read 2026-11-25) for
# gemini-3.1-flash-lite: input $0.25 text / $0.50 audio, output $1.50. The free tier has no charge, but
# Google may use free-tier content to improve its products: no real student data on it.
GEMINI_PRICES = {"gemini-3.1-flash-lite": (0.25, 0.50, 1.50)}


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-3.1-flash-lite", client: httpx.Client | None = None):
        self.model = model
        self._key = api_key
        self._client = client or httpx.Client(timeout=120)

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        p_in, p_audio, p_out = GEMINI_PRICES.get(self.model, GEMINI_PRICES["gemini-3.1-flash-lite"])
        return (tokens_in * (p_audio if audio else p_in) + tokens_out * p_out) / 1e6

    def _call(self, body: dict, timeout: float | None = None) -> GenResult:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        try:
            r = self._client.post(url, json=body, headers={"x-goog-api-key": self._key}, **_to(timeout))
        except httpx.TransportError as e:
            raise TransientProviderError("transport") from e
        if r.status_code == 429:
            if _quota_hit(r):
                raise QuotaExhausted("quota_exhausted")
            raise RateLimited("http_429", _retry_after(r))
        if r.status_code >= 500:
            raise TransientProviderError(f"http_{r.status_code}")
        if r.status_code == 402:
            raise InsufficientCredit("http_402")
        if r.status_code != 200:
            raise ProviderError(f"http_{r.status_code}")
        data = r.json()
        cand = (data.get("candidates") or [{}])[0]
        if cand.get("finishReason") not in (None, "STOP"):
            raise ProviderError("truncated_or_blocked")   # MAX_TOKENS, SAFETY, ...: a cut-off answer is never used, stored or cached
        parts = cand.get("content", {}).get("parts", [])
        u = data.get("usageMetadata", {})
        return GenResult("".join(p.get("text", "") for p in parts), u.get("promptTokenCount", 0),
                         u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0))

    def generate(self, system: str, prompt: str, json_mode: bool = False, timeout: float | None = None) -> GenResult:
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"} if json_mode else {}}
        return self._call(body, timeout)

    def transcribe(self, audio: bytes, mime: str, timeout: float | None = None) -> GenResult:
        import base64
        body = {"contents": [{"role": "user", "parts": [
            {"text": "فرّغ الصوت ده كلمة بكلمة بلغته الأصلية (عربي مصري مع مصطلحات إنجليزية). اكتب النص فقط من غير تلخيص أو إضافات."},
            {"inlineData": {"mimeType": mime, "data": base64.b64encode(audio).decode()}}]}]}
        return self._call(body, timeout)


OCR_PROMPT = ("اكتب النص الموجود في الصورة دي بالظبط زي ما هو مكتوب، بالعربي أو الإنجليزي، وبنفس ترتيب السطور. "
              "ممنوع تضيف شرح أو تلخيص أو كلام من عندك. لو كلمة مش واضحة اكتب [غير واضح] مكانها. لو مفيش نص في الصورة رجّع نص فاضي.")


def _ocr_method(self, image: bytes, mime: str, timeout: float | None = None) -> GenResult:
    import base64
    body = {"contents": [{"role": "user", "parts": [{"text": OCR_PROMPT},
                                                     {"inlineData": {"mimeType": mime, "data": base64.b64encode(image).decode()}}]}]}
    return self._call(body, timeout)


GeminiProvider.ocr_image = _ocr_method  # type: ignore[attr-defined]


class RequestCeiling(httpx.BaseTransport):
    """Hard ceiling on TOTAL outgoing HTTP requests (retries included). The request past the cap is never sent."""
    def __init__(self, max_requests: int, inner: httpx.BaseTransport | None = None):
        self.max, self.count, self.inner = max_requests, 0, inner or httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.count >= self.max:
            raise ProviderError("request_ceiling_reached")
        self.count += 1  # counted before sending: a failed or timed-out attempt still counts
        return self.inner.handle_request(request)


def capped_client(max_requests: int, inner: httpx.BaseTransport | None = None, timeout: float = 120) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=RequestCeiling(max_requests, inner))


# USD per 1M tokens (input, output) from https://developers.cloudflare.com/workers-ai/platform/pricing/ (read 2026-11-25)
CLOUDFLARE_PRICES = {"@cf/openai/gpt-oss-120b": (0.35, 0.75), "@cf/openai/gpt-oss-20b": (0.20, 0.30), "@cf/google/gemma-4-26b-a4b-it": (0.10, 0.30)}

# A reasoning model can spend the whole output budget on hidden thinking and come back with finish_reason "length" and
# no usable JSON. Failing there costs the student the whole wait (measured 11-21 s per question) and returns an error.
# So the same call is repeated with more room before it is given up on. The cut attempt is still billed by the vendor and
# its tokens are counted by the usage figures the vendor returns, so the cost ledger stays truthful.
TRUNCATION_ESCALATION = (8000, 16000)


class _CutByBudget(Exception):
    """Internal signal: the answer was cut by the output budget. Escalated to a bigger budget, never surfaced."""


def _budgets(base: int) -> list[int]:
    """The configured budget first, then every escalation step above it (smallest to largest)."""
    return [base] + [b for b in TRUNCATION_ESCALATION if b > base]


class CloudflareProvider:
    """Workers AI via its OpenAI-compatible chat endpoint (https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/).
    Unit tests use a MOCKED transport. One real diagnostic call (2026-11-25, fictional text, gpt-oss-120b) returned the OpenAI
    chat shape: choices[0].message.content as a string, finish_reason, usage.prompt_tokens/completion_tokens, plus extra fields
    (message.reasoning / reasoning_content, usage.neurons). Only message.content is ever read; reasoning text is dropped, never stored or shown.
    That is one sample, not evidence of reliability. Zero data retention / no training is Cloudflare's stated policy for Workers AI, not something tested here.
    Free allocation usage is metered in Neurons, so estimate_cost reports the paid-rate USD as a conservative ceiling."""
    name = "cloudflare"

    def __init__(self, api_token: str, account_id: str, model: str = "@cf/openai/gpt-oss-120b", client: httpx.Client | None = None,
                 max_tokens: int = 4000):
        if not account_id.replace("-", "").isalnum():
            raise ValueError("bad_account_id")  # the id goes into the URL path: letters and digits only
        self.model, self._token, self._acct = model, api_token, account_id
        self._client = client or httpx.Client(timeout=120)

    def _url(self) -> str:
        return f"https://api.cloudflare.com/client/v4/accounts/{self._acct}/ai/v1/chat/completions"

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        p_in, p_out = CLOUDFLARE_PRICES.get(self.model, CLOUDFLARE_PRICES["@cf/openai/gpt-oss-120b"])
        return (tokens_in * p_in + tokens_out * p_out) / 1e6

    def generate(self, system: str, prompt: str, json_mode: bool = False, timeout: float | None = None) -> GenResult:
        url = self._url()
        budgets = _budgets(getattr(self, "max_tokens", 4000))
        for i, budget in enumerate(budgets):
            body: dict = {"model": self.model, "max_tokens": budget,
                          "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            try:
                r = self._client.post(url, json=body, headers={"Authorization": f"Bearer {self._token}"}, **_to(timeout))
            except httpx.TransportError as e:
                raise TransientProviderError("transport") from e
            if r.status_code == 429:
                if _quota_hit(r):
                    raise QuotaExhausted("quota_exhausted")
                raise RateLimited("http_429", _retry_after(r))
            if r.status_code >= 500:
                raise TransientProviderError(f"http_{r.status_code}")
            if r.status_code == 402:
                raise InsufficientCredit("http_402")
            if r.status_code != 200:
                raise ProviderError(f"http_{r.status_code}")
            try:
                d = r.json()
                ch = d["choices"][0]
                text = ch["message"]["content"]
                u = d.get("usage") or {}
            except (ValueError, KeyError, IndexError, TypeError) as e:
                raise ProviderError("bad_response_shape") from e
            if ch.get("finish_reason") == "length":
                if i + 1 < len(budgets):
                    continue   # the thinking ate the budget: ask again with more room, never parse a cut answer
                raise ProviderError("truncated")
            if not isinstance(text, str) or not text.strip():
                raise ProviderError("bad_response_shape")
            return GenResult(text, int(u.get("prompt_tokens", 0) or 0), int(u.get("completion_tokens", 0) or 0))
        raise ProviderError("truncated")   # unreachable: the last budget either answers or raises above

    def transcribe(self, audio: bytes, mime: str, timeout: float | None = None) -> GenResult:
        raise ProviderError("transcribe_not_supported")  # speech-to-text is a different endpoint, not built


class OpenAICompatProvider(CloudflareProvider):
    """Any server that speaks the OpenAI chat-completions shape (Groq, OpenRouter, Together, a self-hosted vLLM, ...).
    Same request and response handling as the Cloudflare adapter: only choices[0].message.content is read, a length cut-off is an error,
    429 / 5xx are retryable. The base URL must be https and must not point at this machine or a private network. The key goes in the
    Authorization header only. Prices differ per vendor and are not known here, so estimate_cost uses a conservative ceiling:
    the budget gate then still protects the admin's spending limit."""
    name = "openai_compat"
    CEILING = (0.60, 1.20)   # USD per 1M tokens (input, output): a deliberately high stand-in, not a vendor price

    def __init__(self, api_key: str, base_url: str, model: str, client: httpx.Client | None = None, allow_local: bool = False):
        u = urlparse(base_url or "")
        host = (u.hostname or "").lower()
        if allow_local:
            # The self-hosted tier: a model on our own machine or network. http and a private address are the point here,
            # so the public-endpoint rules below do not apply. The key stays optional; the header is sent only when one is set.
            if u.scheme not in ("http", "https") or not host or u.username or u.password:
                raise ValueError("bad_base_url")
            if not model:
                raise ValueError("model_required")
            self.model, self._token, self._base = model, api_key or "local", base_url.rstrip("/")
            self._client = client or httpx.Client(timeout=120)
            return
        if u.scheme != "https" or not host or u.username or u.password:
            raise ValueError("bad_base_url")
        if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
            raise ValueError("bad_base_url")
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified:
                raise ValueError("bad_base_url")
        except ValueError as e:
            if str(e) == "bad_base_url":
                raise
        from ..core.netguard import is_private_host
        if client is None and is_private_host(host):      # a public-looking name that resolves to a private address (checked each time a provider is built)
            raise ValueError("bad_base_url")
        if not model:
            raise ValueError("model_required")
        self.model, self._token, self._base = model, api_key, base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=120)

    def _url(self) -> str:
        return self._base + "/chat/completions"

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        return (tokens_in * self.CEILING[0] + tokens_out * self.CEILING[1]) / 1e6


# OpenRouter: one key in the environment and many vendors behind it. The model list is a setting (its order is the
# fallback order), so changing the model or adding a cheaper one needs no code change. Prices per 1M tokens from
# https://openrouter.ai/api/v1/models (read 2026-12-08): gpt-oss-120b $0.09/$0.36, gemini-2.5-flash-lite $0.10/$0.40,
# deepseek-v4-flash $0.09/$0.18. A model that is not in this table uses the conservative ceiling above.
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
OPENROUTER_PRICES = {"openai/gpt-oss-120b": (0.09, 0.36), "google/gemini-2.5-flash-lite": (0.10, 0.40),
                     "deepseek/deepseek-v4-flash": (0.09, 0.18)}
OPENROUTER_MODELS_DEFAULT = ("openai/gpt-oss-120b", "google/gemini-2.5-flash-lite", "deepseek/deepseek-v4-flash")


def openrouter_key() -> str:
    """The key lives in the environment only (OPENROUTER_API_KEY): never in the DB, a log line or an error string."""
    return (os.environ.get("OPENROUTER_API_KEY") or "").strip()


def openrouter_models_from_env() -> list[str]:
    raw = (os.environ.get("OPENROUTER_MODELS") or "").strip()
    return [m.strip() for m in raw.split(",") if m.strip()] or list(OPENROUTER_MODELS_DEFAULT)


class OpenRouterProvider(OpenAICompatProvider):
    """OpenRouter (https://openrouter.ai/docs): an OpenAI-compatible gateway to many vendors behind one key.

    The model list is tried in order when the model itself is the problem: 404 (unknown model), 400 (this model cannot
    serve the request, for example no JSON mode) or a cut-off answer. A rate limit, a 5xx or a dropped connection is not
    a model fault and is raised as transient, so the router retries the same model or fails over on its own terms.
    401/403 stop the whole provider: a rejected key is the same for every model behind it.
    Unit tests use a MOCKED transport. No real OpenRouter call has been made from this repo yet."""
    name = "openrouter"

    def __init__(self, api_key: str, models: list[str] | tuple[str, ...], client: httpx.Client | None = None):
        ms = [m.strip() for m in models if m and m.strip()]
        if not ms:
            raise ValueError("model_required")
        super().__init__(api_key, OPENROUTER_BASE, ms[0], client)
        self.models, self.model = ms, ms[0]

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        p_in, p_out = OPENROUTER_PRICES.get(self.model, self.CEILING)
        return (tokens_in * p_in + tokens_out * p_out) / 1e6

    def generate(self, system: str, prompt: str, json_mode: bool = False, timeout: float | None = None) -> GenResult:
        last: Exception | None = None
        for m in self.models:
            self.model = m
            try:
                return super().generate(system, prompt, json_mode, timeout)
            except TransientProviderError:
                raise                        # rate limit / 5xx / transport: the same model, and the router decides
            except InsufficientCredit:
                raise                        # the balance, not the model: another model on this key fails the same way
            except ProviderError as e:
                if str(e) in ("http_401", "http_403"):
                    raise                    # the key, not the model: another model would be rejected the same way
                last = e                     # the model itself: try the next one in the list
        assert last is not None
        raise last


ANTHROPIC_VERSION = "2023-06-01"


class ClaudeProvider:
    """Anthropic Messages API (https://docs.anthropic.com/en/api/messages). The shape differs from the OpenAI one: the key goes in
    x-api-key, an anthropic-version header is required, the system prompt is a top-level field, max_tokens is mandatory, and the
    answer is a list of content blocks of which only the text blocks are read. stop_reason "max_tokens" means the answer was cut
    off: that is an error here, never a partial answer. Vendor prices change per model, so none are hardcoded: estimate_cost uses a
    deliberately high ceiling and the budget gate stays conservative. There is no response_format field on this API, so
    json_mode is enforced the way the Messages API allows: the reply is prefilled with an opening brace, which the model
    must continue, and the brace is put back on the text we return. No real Anthropic call has been made from this repo
    yet: unit tests use a mocked transport."""
    name = "anthropic"
    CEILING = (6.0, 30.0)   # USD per 1M tokens (input, output): a conservative stand-in, not a vendor quote

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-5", client: httpx.Client | None = None):
        if not model:
            raise ValueError("model_required")
        self.model, self._key = model, api_key
        self._client = client or httpx.Client(timeout=120)

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        return (tokens_in * self.CEILING[0] + tokens_out * self.CEILING[1]) / 1e6

    def generate(self, system: str, prompt: str, json_mode: bool = False, timeout: float | None = None) -> GenResult:
        budgets = _budgets(getattr(self, "max_tokens", 4000))
        for i, budget in enumerate(budgets):
            try:
                return self._generate_once(system, prompt, budget, timeout, json_mode)
            except _CutByBudget:
                if i + 1 >= len(budgets):
                    raise ProviderError("truncated") from None

    def _generate_once(self, system: str, prompt: str, budget: int, timeout: float | None = None,
                       json_mode: bool = False) -> GenResult:
        messages: list[dict] = [{"role": "user", "content": prompt}]
        if json_mode:
            # The documented way to make this API answer in JSON: start the reply for it. A prefill is not an instruction
            # the model may ignore, so the answer comes back as a JSON object body instead of a paragraph about one.
            messages.append({"role": "assistant", "content": "{"})
        body: dict = {"model": self.model, "max_tokens": budget, "system": system, "messages": messages}
        try:
            r = self._client.post("https://api.anthropic.com/v1/messages", json=body,
                                  headers={"x-api-key": self._key, "anthropic-version": ANTHROPIC_VERSION}, **_to(timeout))
        except httpx.TransportError as e:
            raise TransientProviderError("transport") from e
        if r.status_code == 429:
            if _quota_hit(r):
                raise QuotaExhausted("quota_exhausted")
            raise RateLimited("http_429", _retry_after(r))
        if r.status_code >= 500:
            raise TransientProviderError(f"http_{r.status_code}")
        if r.status_code == 402:
            raise InsufficientCredit("http_402")
        if r.status_code != 200:
            raise ProviderError(f"http_{r.status_code}")
        try:
            d = r.json()
            if d.get("stop_reason") == "max_tokens":
                raise _CutByBudget()
            blocks = d.get("content") or []
            text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
            if json_mode and not text.lstrip().startswith("{"):
                text = "{" + text          # the prefill we sent is not part of the reply: put it back
            u = d.get("usage") or {}
            tokens_in, tokens_out = int(u.get("input_tokens", 0) or 0), int(u.get("output_tokens", 0) or 0)
        except (ValueError, KeyError, TypeError) as e:
            raise ProviderError("bad_response_shape") from e
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("bad_response_shape")
        return GenResult(text, tokens_in, tokens_out)

    def transcribe(self, audio: bytes, mime: str, timeout: float | None = None) -> GenResult:
        raise ProviderError("transcribe_not_supported")   # no speech-to-text endpoint is wired for this vendor


def get_provider() -> AiProvider | None:
    """None when no key is configured: the app then says 'AI not connected' and fabricates nothing."""
    s = get_settings()
    if s.ai_provider == "e2e-fake":
        # The browser end-to-end test drives a real server with a scripted model. Two switches must agree before it
        # loads, so a stray setting in production can never turn AI into canned text.
        import os
        if os.environ.get("MSP_ALLOW_E2E_PROVIDER") != "1":
            return None
        from .e2e_provider import E2EFakeProvider
        return E2EFakeProvider()
    if s.ai_provider == "openrouter":
        # Same switch the registry honours: OpenRouter is the one provider here that can spend real credit, so the
        # env-key fallback stays closed unless an admin wrote "1". A missing setting or a broken read means closed.
        try:
            from ..core.db import new_session
            from ..core.settings_store import get_setting
            _db = new_session()
            try:
                allowed = get_setting(_db, "ai_openrouter_enabled") == "1"
            finally:
                _db.close()
        except Exception:  # noqa: BLE001
            allowed = False
        if not allowed or not openrouter_key():
            return None
        return OpenRouterProvider(openrouter_key(), openrouter_models_from_env())
    if s.ai_provider == "cloudflare":
        return CloudflareProvider(s.cloudflare_api_token, s.cloudflare_account_id, s.cloudflare_model) if s.cloudflare_api_token and s.cloudflare_account_id else None
    return GeminiProvider(s.gemini_api_key, s.gemini_model) if s.gemini_api_key else None


class ImageProvider(Protocol):
    """Contract for generated educational illustrations. NO adapter exists yet: see docs/ILLUSTRATIONS.md.
    An adapter must return PNG/WebP bytes and the cost it actually incurred; it must never be called without
    the admin cost gate (a per-image approval and a daily cap) and must never receive student-uploaded images."""
    name: str

    def estimate_cost(self) -> float: ...
    def generate_image(self, prompt: str) -> tuple[bytes, str, float]: ...  # (bytes, mime, cost_usd)


def get_image_provider() -> ImageProvider | None:
    """Always None until a real adapter is built and approved. The UI then shows an honest unavailable state."""
    return None
