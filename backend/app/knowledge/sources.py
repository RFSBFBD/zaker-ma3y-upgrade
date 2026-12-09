"""Admin service for approved reference sources.

A source is only usable when it has a licence the platform may use commercially, a credit line, and a review
by a human admin who then publishes it. Everything starts as a draft, so nothing an admin pastes in reaches a
student before they press publish.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..faculties.registry import FACULTIES
from ..models import MedicalChunk, MedicalSource, User
from . import licences
from .chunking import chunk_text

MAX_SOURCE_CHARS = 400_000
MIN_SOURCE_CHARS = 200
LANGUAGES = ("ar", "en")
KINDS = ("textbook", "guideline", "reference", "paper", "notes")


class SourceError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _text(v: str | None, lo: int, hi: int, code: str) -> str:
    s = " ".join((v or "").split())
    if not lo <= len(s) <= hi:
        raise SourceError(code)
    return s


def create_source(db: Session, admin: User, *, title: str, text: str, licence: str, attribution: str,
                  url: str = "", authors: str = "", publisher: str = "", edition: str = "", year: int | None = None,
                  language: str = "ar", kind: str = "textbook", faculties: list[str] | None = None,
                  subjects: list[str] | None = None, notes: str = "") -> MedicalSource:
    """Register a source and split it into chunks. Draft until an admin publishes it."""
    if not licences.is_allowed(licence):
        raise SourceError("licence_not_allowed")
    title = _text(title, 3, 200, "bad_title")
    attribution = _text(attribution, 5, 500, "bad_attribution")
    if language not in LANGUAGES:
        raise SourceError("bad_language")
    if kind not in KINDS:
        raise SourceError("bad_kind")
    if url and not url.startswith("https://"):
        raise SourceError("bad_url")            # a reference the student can check must be https
    if year is not None and not 1500 <= int(year) <= 2100:
        raise SourceError("bad_year")
    body = (text or "").strip()
    if not MIN_SOURCE_CHARS <= len(body) <= MAX_SOURCE_CHARS:
        raise SourceError("bad_text_length")
    fac = list(dict.fromkeys(faculties or ["*"]))
    if any(f != "*" and f not in FACULTIES for f in fac):
        raise SourceError("bad_faculty")
    checksum = hashlib.sha256(body.encode()).hexdigest()
    if db.scalar(select(MedicalSource).where(MedicalSource.checksum == checksum)):
        raise SourceError("duplicate_source")
    chunks = chunk_text(body)
    if not chunks:
        raise SourceError("empty_after_chunking")
    src = MedicalSource(title=title, title_en="", kind=kind, authors=authors.strip()[:500], edition=edition.strip()[:60],
                        publisher=publisher.strip()[:200], year=year, url=url.strip()[:400], licence=licence,
                        attribution=attribution, language=language, faculties=fac, subjects=[s for s in (subjects or [])][:12],
                        notes=notes.strip()[:2000], status="draft", checksum=checksum, chars=len(body), chunks=len(chunks))
    db.add(src)
    db.flush()
    for ch in chunks:
        db.add(MedicalChunk(source_id=src.id, n=ch["n"], heading=ch["heading"], page=ch["page"], text=ch["text"],
                            tokens=max(1, len(ch["text"]) // 3)))
    db.flush()
    return src


def publish(db: Session, admin: User, source_id: int) -> MedicalSource:
    src = db.get(MedicalSource, source_id)
    if not src:
        raise SourceError("not_found")
    if not src.chunks:
        raise SourceError("empty_source")
    src.status, src.reviewed_by, src.reviewed_at = "published", admin.id, datetime.now(timezone.utc)
    db.flush()
    return src


def retire(db: Session, source_id: int) -> MedicalSource:
    """Retire, never delete: answers already given point at these chunks, and a student must still be able to see
    where a quoted sentence came from."""
    src = db.get(MedicalSource, source_id)
    if not src:
        raise SourceError("not_found")
    src.status = "retired"
    db.flush()
    return src


def admin_list(db: Session) -> list[dict]:
    rows = db.scalars(select(MedicalSource).order_by(MedicalSource.id.desc())).all()
    return [{"id": s.id, "title": s.title, "kind": s.kind, "licence": s.licence, "status": s.status, "chunks": s.chunks,
             "chars": s.chars, "faculties": s.faculties or [], "language": s.language, "url": s.url, "year": s.year,
             "publisher": s.publisher, "authors": s.authors, "attribution": s.attribution,
             "reviewed_at": s.reviewed_at.isoformat() if s.reviewed_at else None} for s in rows]


def student_catalogue(db: Session, faculty_id: str) -> list[dict]:
    """What the student is allowed to see about the library: titles, licences and credit lines, never drafts."""
    rows = db.scalars(select(MedicalSource).where(MedicalSource.status == "published").order_by(MedicalSource.title)).all()
    return [{"id": s.id, "title": s.title, "authors": s.authors, "publisher": s.publisher, "year": s.year,
             "licence": s.licence, "licence_label": licences.label(s.licence), "attribution": s.attribution, "url": s.url,
             "chunks": s.chunks} for s in rows if "*" in (s.faculties or []) or faculty_id in (s.faculties or [])]


def preview(db: Session, source_id: int, limit: int = 5) -> dict:
    src = db.get(MedicalSource, source_id)
    if not src:
        raise SourceError("not_found")
    chunks = db.scalars(select(MedicalChunk).where(MedicalChunk.source_id == source_id).order_by(MedicalChunk.n).limit(limit)).all()
    return {"id": src.id, "title": src.title, "status": src.status, "licence": src.licence, "attribution": src.attribution,
            "chunks": [{"n": c.n, "heading": c.heading, "page": c.page, "text": c.text} for c in chunks]}
