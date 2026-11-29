"""AI-drawn illustrations through Cloudflare Workers AI (FLUX schnell), inside the free daily allowance.
Always a DRAFT labelled "AI-generated, not medically accurate"; the admin reviews each image before publishing.
The prompt is written by the admin (never student content). The key is decrypted here, in memory, and never logged or returned."""
from __future__ import annotations
import base64
import re
import httpx

MODEL = "@cf/black-forest-labs/flux-1-schnell"
AI_LICENSE = "AI-GENERATED"
AI_LABEL = "AI-generated, not medically accurate"
STYLE = "simple flat educational illustration, clean shapes, white background, no text, no letters, no labels"
MAX_BYTES = 400_000


class AiImageError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def generate(prompt: str, account_id: str, token: str, client: httpx.Client | None = None) -> bytes:
    if not re.fullmatch(r"[0-9a-fA-F]{32}", account_id or ""):
        raise AiImageError("bad_account_id")
    if not token:
        raise AiImageError("no_key")
    c = client or httpx.Client(timeout=60)
    try:
        r = c.post(f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{MODEL}",
                   headers={"Authorization": f"Bearer {token}"}, json={"prompt": f"{prompt}. {STYLE}", "steps": 4})
    except httpx.HTTPError:
        raise AiImageError("unreachable")
    if r.status_code in (401, 403):
        raise AiImageError("auth")
    if r.status_code == 429:
        raise AiImageError("quota")
    if r.status_code != 200:
        raise AiImageError("provider_error")
    try:
        img = base64.b64decode(r.json()["result"]["image"], validate=False)
    except Exception:
        raise AiImageError("bad_response")
    return img


def shrink(img: bytes) -> bytes:
    """The model returns a 1024px JPEG (about 100-200 KB). Re-encode smaller only if it is over the library's preview cap."""
    if len(img) <= MAX_BYTES:
        return img
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(img)).convert("RGB")
        for side, q in ((768, 80), (640, 75), (512, 70)):
            im.thumbnail((side, side)); b = io.BytesIO(); im.save(b, "JPEG", quality=q)
            if b.tell() <= MAX_BYTES:
                return b.getvalue()
    except Exception:
        pass
    raise AiImageError("too_large")
