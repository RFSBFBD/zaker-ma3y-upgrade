"""The only module that talks to an external model. Everything reaches it through the budget gate."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Protocol
import httpx

from ..core.config import get_settings


class TransientProviderError(Exception):
    """Rate limit or server error: safe to retry once."""


class ProviderError(Exception):
    pass


@dataclass
class GenResult:
    text: str
    tokens_in: int
    tokens_out: int


class AiProvider(Protocol):
    name: str
    model: str

    def generate(self, system: str, prompt: str, json_mode: bool = False) -> GenResult: ...
    def transcribe(self, audio: bytes, mime: str) -> GenResult: ...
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

    def _call(self, body: dict) -> GenResult:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        try:
            r = self._client.post(url, json=body, headers={"x-goog-api-key": self._key})
        except httpx.TransportError as e:
            raise TransientProviderError("transport") from e
        if r.status_code == 429 or r.status_code >= 500:
            raise TransientProviderError(f"http_{r.status_code}")
        if r.status_code != 200:
            raise ProviderError(f"http_{r.status_code}")
        data = r.json()
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        u = data.get("usageMetadata", {})
        return GenResult("".join(p.get("text", "") for p in parts), u.get("promptTokenCount", 0),
                         u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0))

    def generate(self, system: str, prompt: str, json_mode: bool = False) -> GenResult:
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"} if json_mode else {}}
        return self._call(body)

    def transcribe(self, audio: bytes, mime: str) -> GenResult:
        import base64
        body = {"contents": [{"role": "user", "parts": [
            {"text": "فرّغ الصوت ده كلمة بكلمة بلغته الأصلية (عربي مصري مع مصطلحات إنجليزية). اكتب النص فقط من غير تلخيص أو إضافات."},
            {"inlineData": {"mimeType": mime, "data": base64.b64encode(audio).decode()}}]}]}
        return self._call(body)


def get_provider() -> AiProvider | None:
    """None when no key is configured: the app then says 'AI not connected' and fabricates nothing."""
    s = get_settings()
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
