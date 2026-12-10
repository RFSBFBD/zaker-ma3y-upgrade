"""Hybrid retrieval: word-based ranking (study.retrieve) merged with multilingual embeddings (bge-m3, MIT) by reciprocal rank fusion.
Embeddings come from Cloudflare Workers AI inside its free allowance; nothing runs in the container (a local model needs ~760 MB RAM).
Any failure (no key, quota, network) returns None and the caller keeps the word-based result: Q&A never depends on this."""
from __future__ import annotations
import hashlib
import logging
import math
import re
import struct
from collections import Counter
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

MODEL = "@cf/baai/bge-m3"
BATCH = 20
MAX_SEGMENTS = 400
MIN_SEMANTIC = 0.40   # measured: off-topic questions score 0.26-0.36 against a lecture, on-topic paraphrases 0.27-0.73 (no clean line: the answer gates still decide)
client_factory = lambda: None     # tests replace this with a mocked httpx.Client
log = logging.getLogger(__name__)


def credentials(db: Session) -> tuple[str, str] | None:
    from ..core import secrets
    from ..core.config import get_settings
    from ..models import AiProviderRow
    try:
        row = db.scalar(select(AiProviderRow).where(AiProviderRow.kind == "cloudflare", AiProviderRow.enabled.is_(True), AiProviderRow.key_enc != "").order_by(AiProviderRow.id))
        if row and row.account_id:
            return row.account_id, secrets.decrypt(row.key_enc)
    except Exception:  # noqa: BLE001 - e.g. no master secret: just no embeddings
        return None
    st = get_settings()
    return (st.cloudflare_account_id, st.cloudflare_api_token) if st.cloudflare_account_id and st.cloudflare_api_token else None


def embed(texts: list[str], creds: tuple[str, str]) -> list[list[float]] | None:
    acct, token = creds
    if not re.fullmatch(r"[0-9a-fA-F]{32}", acct or "") or not token:
        return None
    c = client_factory() or httpx.Client(timeout=40)
    out: list[list[float]] = []
    try:
        for i in range(0, len(texts), BATCH):
            r = c.post(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{MODEL}", headers={"Authorization": f"Bearer {token}"},
                       json={"text": [t[:2000] for t in texts[i:i + BATCH]]})
            if r.status_code != 200:
                return None
            data = r.json()["result"]["data"]
            if len(data) != len(texts[i:i + BATCH]):
                return None
            out += data
    except Exception:  # noqa: BLE001
        return None
    return out


def _pack(vs: list[list[float]]) -> bytes:
    return b"".join(struct.pack(f"<{len(v)}f", *v) for v in vs)


def _unpack(b: bytes, n: int) -> list[list[float]]:
    d = len(b) // 4 // n
    return [list(struct.unpack_from(f"<{d}f", b, i * d * 4)) for i in range(n)]


def lecture_vectors(db: Session, lecture, texts: list[str], creds: tuple[str, str]) -> list[list[float]] | None:
    """Vectors for this lecture's segments: computed once, stored on the lecture, recomputed only if the segments change."""
    if not texts or len(texts) > MAX_SEGMENTS:
        return None
    sha = hashlib.sha256("\n".join(texts).encode()).hexdigest()
    if lecture.seg_vecs and lecture.seg_vecs_sha == sha:
        try:
            return _unpack(lecture.seg_vecs, len(texts))
        except Exception:  # noqa: BLE001
            pass
    vs = embed(texts, creds)
    if vs is None:
        return None
    lecture.seg_vecs, lecture.seg_vecs_sha = _pack(vs), sha
    return vs


def _cos(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def rrf(rankings: list[list[int]], k: int = 60) -> list[int]:
    sc: Counter[int] = Counter()
    for r in rankings:
        for pos, n in enumerate(r):
            sc[n] += 1 / (k + pos + 1)
    return [n for n, _ in sorted(sc.items(), key=lambda x: (-x[1], x[0]))]


def hybrid_hits(db: Session, lecture, segs, question: str, lexical: list, k: int):
    """Top-k segments by fusing the word ranking with the embedding ranking. Returns None when embeddings are unavailable."""
    return hybrid_hits_ex(db, lecture, segs, question, lexical, k)[0]


def hybrid_hits_ex(db: Session, lecture, segs, question: str, lexical: list, k: int) -> tuple[list | None, str]:
    """Same as hybrid_hits, but says why there is no answer: (segments, reason).

    reason is "ok" or "rejected" when the path actually ran on this lecture ("rejected" = it ran and nothing was close
    enough), and "no_credentials" or "api_failed" when it could not run at all. The caller needs that difference: a
    refusal is only "the answer is not in this lecture" once the embeddings have really been consulted.
    """
    creds = credentials(db)
    if not creds or not segs:
        return None, "no_credentials"
    vs = lecture_vectors(db, lecture, [s.text for s in segs], creds)
    if not vs:
        return None, "api_failed"
    qv = embed([question], creds)
    if not qv:
        return None, "api_failed"
    cs = [_cos(qv[0], v) for v in vs]
    if not lexical and max(cs) < MIN_SEMANTIC:
        # Calibration signal only: one number, no question and no lecture text. Read it from the service log to tune
        # MIN_SEMANTIC on real rejections instead of the estimated band in the comment above.
        log.info("embed.reject max_cs=%.3f segments=%d", max(cs), len(segs))
        return None, "rejected"    # it ran; no shared words and not even close in meaning
    sem = [segs[j].n for j in sorted(range(len(segs)), key=lambda j: -cs[j])]
    from .study import retrieve
    full = [s.n for s in retrieve(segs, question, len(segs))]
    by_n = {s.n: s for s in segs}
    return sorted((by_n[n] for n in rrf([full, sem])[:k]), key=lambda s: s.n), "ok"
