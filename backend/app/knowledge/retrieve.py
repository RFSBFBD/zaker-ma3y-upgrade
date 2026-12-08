"""Retrieval over the approved medical sources (the "knowledge base").

Same shape as the lecture retrieval that already ships (word ranking + optional bge-m3 embeddings fused by
reciprocal rank fusion), with two differences that matter for a curated library:

  * only PUBLISHED sources for the student's faculty are searched, so a draft an admin has not reviewed is
    never quoted to a student;
  * the licence, credit line and page are carried on every hit, because the answer has to show them.

The lexical ranking is pure and testable offline. Embeddings are optional: without a Cloudflare key the word
ranking is used, exactly like the lecture path.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MedicalChunk, MedicalSource
from ..orchestration.study import tokenize

MIN_KEEP_RATIO = 0.2        # a hit scoring under this share of the best hit is not worth a prompt line
MAX_CHUNKS_SCANNED = 4000   # a curated library stays far below this; past it, move to tsvector/pgvector
MAX_VECTOR_CHUNKS = 600     # embedding a whole library in one question would cost real money and time


@dataclass(frozen=True)
class ChunkHit:
    source_id: int
    chunk_id: int
    n: int
    heading: str
    page: str
    text: str
    title: str
    url: str
    licence: str
    attribution: str
    score: float = 0.0


def rank(texts: list[str], query: str, k: int = 4) -> list[tuple[int, float]]:
    """Pure IDF-weighted word ranking: [(index, score)] best first. A rare term (a drug name) outweighs a common one."""
    q = set(tokenize(query))
    if not q or not texts:
        return []
    toks = [set(tokenize(t)) for t in texts]
    n = len(texts)
    df = {t: sum(1 for ts in toks if t in ts) for t in q}
    scored: list[tuple[int, float]] = []
    for i, ts in enumerate(toks):
        sc = sum(math.log(1 + n / df[t]) for t in q if t in ts and df[t])
        if sc > 0:
            scored.append((i, sc))
    scored.sort(key=lambda x: (-x[1], x[0]))
    if not scored:
        return []
    floor = scored[0][1] * MIN_KEEP_RATIO
    return [(i, sc) for i, sc in scored if sc >= floor][:k]


def _visible_sources(db: Session, faculty_id: str) -> list[MedicalSource]:
    rows = db.scalars(select(MedicalSource).where(MedicalSource.status == "published").order_by(MedicalSource.id)).all()
    return [s for s in rows if "*" in (s.faculties or []) or faculty_id in (s.faculties or [])]


def _chunks_of(db: Session, source_ids: list[int]) -> list[tuple[MedicalChunk, MedicalSource]]:
    if not source_ids:
        return []
    by_id = {s.id: s for s in db.scalars(select(MedicalSource).where(MedicalSource.id.in_(source_ids))).all()}
    rows = db.scalars(select(MedicalChunk).where(MedicalChunk.source_id.in_(source_ids))
                      .order_by(MedicalChunk.source_id, MedicalChunk.n).limit(MAX_CHUNKS_SCANNED)).all()
    return [(c, by_id[c.source_id]) for c in rows if c.source_id in by_id]


def _hit(chunk: MedicalChunk, src: MedicalSource, score: float = 0.0) -> ChunkHit:
    return ChunkHit(source_id=src.id, chunk_id=chunk.id, n=chunk.n, heading=chunk.heading, page=chunk.page, text=chunk.text,
                    title=src.title, url=src.url, licence=src.licence, attribution=src.attribution, score=score)


def search(db: Session, query: str, faculty_id: str, k: int = 4) -> list[ChunkHit]:
    """Word-based search over the published library. Empty list means the library says nothing about this question."""
    pairs = _chunks_of(db, [s.id for s in _visible_sources(db, faculty_id)])
    if not pairs:
        return []
    ranked = rank([c.text for c, _ in pairs], query, k)
    return [_hit(pairs[i][0], pairs[i][1], round(sc, 3)) for i, sc in ranked]


def _vectors(db: Session, pairs: list[tuple[MedicalChunk, MedicalSource]]) -> list[list[float]] | None:
    """Chunk vectors, computed once and stored on the chunk (only when the text changed). Never fatal: None means word search only."""
    from ..orchestration import embed
    creds = embed.credentials(db)
    if not creds or not pairs or len(pairs) > MAX_VECTOR_CHUNKS:
        return None
    todo = [(c, hashlib.sha256(c.text.encode()).hexdigest()) for c, _ in pairs]
    if any(c.vecs is None or c.vecs_sha != sha for c, sha in todo):
        fresh = embed.embed([c.text for c, _ in pairs], creds)
        if not fresh:
            return None
        for (c, sha), v in zip(todo, fresh):
            c.vecs, c.vecs_sha = embed._pack([v]), sha
        db.flush()
    try:
        return embed._unpack(b"".join(c.vecs for c, _ in pairs), len(pairs))
    except Exception:  # noqa: BLE001 - a corrupt cache must not break an answer
        return None


def hybrid(db: Session, query: str, faculty_id: str, k: int = 4) -> list[ChunkHit]:
    """Word ranking fused with embeddings. Falls back to the word ranking whenever embeddings are unavailable."""
    pairs = _chunks_of(db, [s.id for s in _visible_sources(db, faculty_id)])
    if not pairs:
        return []
    lexical = [i for i, _ in rank([c.text for c, _ in pairs], query, len(pairs))]
    from ..orchestration import embed
    creds = embed.credentials(db)
    vecs = _vectors(db, pairs) if creds else None
    if not vecs:
        return [_hit(pairs[i][0], pairs[i][1]) for i in lexical[:k]]
    qv = embed.embed([query], creds)
    if not qv:
        return [_hit(pairs[i][0], pairs[i][1]) for i in lexical[:k]]
    cs = [embed._cos(qv[0], v) for v in vecs]
    semantic = sorted(range(len(pairs)), key=lambda j: -cs[j])
    order = embed.rrf([lexical, semantic])[:k]
    return [_hit(pairs[i][0], pairs[i][1], round(cs[i], 3)) for i in sorted(order)]
