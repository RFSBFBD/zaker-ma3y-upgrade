from __future__ import annotations
import tempfile
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access.service import can_add_subject, get_access
from ..core.settings_store import get_num
from ..jobs.queue import enqueue
from ..models import Lecture, Subject, Upload, User
from ..orchestration import budget
from ..orchestration.agent import run_goal
from ..orchestration.provider import AiProvider, ProviderError, TransientProviderError
from . import convert, similar, storage


class IngestError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def create_subject(db: Session, user: User, name: str) -> Subject:
    name = name.strip()[:80]
    if len(name) < 2:
        raise IngestError("subject_name")
    if not can_add_subject(db, user):
        raise IngestError("subject_limit")
    s = Subject(user_id=user.id, name=name)
    db.add(s)
    db.flush()
    return s


def ingest(db: Session, user: User, subject_id: int, title: str, data: bytes, accept_loss: bool = False) -> tuple[Lecture, bool]:
    """Accept an original file. Returns (lecture, is_new). Nothing is converted here; a job does that."""
    access = get_access(db, user)
    if access.state == "locked":
        raise IngestError("locked")
    subject = db.get(Subject, subject_id)
    if not subject or subject.user_id != user.id:
        raise IngestError("subject_not_found")
    kind = convert.sniff_kind(data)
    if kind is None:
        raise IngestError("unsupported_type")
    minutes = 0.0
    if kind == "audio":
        minutes = (convert.probe_duration(data) or 0) / 60
        if minutes > get_num(db, "max_recording_min"):
            raise IngestError("recording_too_long")
        if access.state == "trial" and minutes > get_num(db, "trial_per_recording_min"):
            raise IngestError("per_recording_cap")
    sha = storage.sha256_bytes(data)
    try:
        up, is_new = storage.reserve_upload(db, user, len(data), {"pdf": "application/pdf", "text": "text/plain", "audio": "audio/*"}[kind], sha)
    except storage.QuotaError as e:
        raise IngestError(e.code) from e
    if not is_new:
        lec = db.get(Lecture, up.lecture_id) if up.lecture_id else None
        if lec:
            return lec, False
    lec = Lecture(user_id=user.id, subject_id=subject.id, title=title.strip()[:120] or "محاضرة", source=kind, duration_min=minutes, status="queued")
    db.add(lec)
    db.flush()
    up.lecture_id, up.accept_loss = lec.id, accept_loss
    up.temp_path = storage.write_temp(up, data)
    up.status = "stored"
    enqueue(db, "convert_lecture", {"upload_id": up.id, "lecture_id": lec.id}, f"convert:{up.id}")
    db.flush()
    return lec, True


def retry_lecture(db: Session, user: User, lecture_id: int, accept_loss: bool = False) -> bool:
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status not in ("failed", "needs_ai"):
        return False
    up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id).order_by(Upload.id.desc()))
    if lec.transcript:  # conversion already done: only the study pack is missing
        lec.status, lec.error = "processing", None
        enqueue(db, "study_pack", {"lecture_id": lec.id}, f"pack:{lec.id}:{datetime.now(timezone.utc).timestamp()}")
        return True
    if not up or not up.temp_path:
        return False  # the original is gone (retention ended): the student must upload again
    up.status, up.error, up.retain_until = "stored", None, None
    if accept_loss:
        up.accept_loss = True  # the student agreed that images are not kept
    lec.status, lec.error = "queued", None
    enqueue(db, "convert_lecture", {"upload_id": up.id, "lecture_id": lec.id}, f"convert:{up.id}:{datetime.now(timezone.utc).timestamp()}")
    return True


def _fail_upload(db: Session, up: Upload, lec: Lecture, code: str, lecture_status: str = "failed") -> None:
    up.status, up.error = "failed", code
    up.retain_until = datetime.now(timezone.utc) + timedelta(hours=get_num(db, "failed_retention_hours"))
    lec.status, lec.error = lecture_status, code


def convert_job(db: Session, provider: AiProvider | None, payload: dict) -> None:
    """Idempotent: safe to run again after a crash. The original is deleted only after verification."""
    up = db.get(Upload, payload["upload_id"])
    lec = db.get(Lecture, payload["lecture_id"])
    if not up or not lec:
        return
    if up.status == "converted" or not up.temp_path:
        return
    user = db.get(User, lec.user_id)
    assert user
    up.status, lec.status = "converting", "transcribing" if lec.source == "audio" else "processing"
    db.commit()
    try:
        md = _to_markdown(db, provider, user, up, lec)
    except convert.ConversionError as e:
        db.rollback()
        _fail_upload(db, up, lec, e.code, "needs_ai" if e.code == "ai_not_connected" else "failed")
        db.commit()
        return
    others = [(i, t, tx) for i, t, tx in db.execute(select(Lecture.id, Lecture.title, Lecture.transcript).where(
        Lecture.user_id == user.id, Lecture.id != lec.id, Lecture.transcript.is_not(None)))]
    dup = similar.find_duplicate(md, others, get_num(db, "dup_similarity"))
    if dup:  # same content already studied: the text is NOT stored, the original goes, nothing more is charged
        up.status, lec.status, lec.error = "duplicate", "failed", "duplicate_content"
        storage.delete_original(db, up)
        db.commit()
        return
    try:
        storage.check_derived_fits(db, user, len(md.encode()), replacing=lec.md_bytes + lec.pack_bytes)
    except storage.QuotaError as e:
        db.rollback()
        _fail_upload(db, up, lec, e.code)
        db.commit()
        return
    lec.transcript, lec.md_bytes, lec.status = md, len(md.encode()), "processing"
    up.status = "converted"
    storage.delete_original(db, up)  # verified: the original is removed now
    enqueue(db, "study_pack", {"lecture_id": lec.id}, f"pack:{lec.id}:0")
    db.commit()


def _to_markdown(db: Session, provider: AiProvider | None, user: User, up: Upload, lec: Lecture) -> str:
    assert up.temp_path
    if lec.source == "text":
        with open(up.temp_path, "rb") as f:
            return convert.text_to_md(f.read())
    if lec.source == "pdf":
        return convert.pdf_to_md(up.temp_path, up.accept_loss).md
    # audio
    if provider is None:
        raise convert.ConversionError("ai_not_connected")
    with tempfile.TemporaryDirectory() as wd:
        chunks = convert.split_audio(up.temp_path, wd)
        texts: list[str] = list(up.partial or [])  # chunks finished by an earlier attempt are not transcribed (or paid) again
        for i, (path, minutes) in enumerate(chunks):
            if i < len(texts):
                continue
            est = provider.estimate_cost(int(minutes * 60 * 32), int(minutes * 60 * 4), audio=True)
            r = budget.reserve(db, user, "recording", minutes, est, f"rec:{up.id}:{i}:{int(datetime.now(timezone.utc).timestamp())}")
            if not r.ok:
                db.commit()
                raise convert.ConversionError(r.reason or "budget")
            db.commit()
            try:
                res = provider.transcribe(path.read_bytes(), "audio/ogg")
            except (TransientProviderError, ProviderError) as e:
                budget.release(db, r.id or 0)
                db.commit()
                raise convert.ConversionError("provider_error") from e
            budget.finalize(db, r.id or 0, provider.estimate_cost(res.tokens_in, res.tokens_out, audio=True), provider.name,
                            provider.model, res.tokens_in, res.tokens_out)
            db.commit()
            texts.append(res.text)
            up.partial = list(texts)
            db.commit()
        md = convert.chunks_to_md(texts, [m for _, m in chunks])
        convert.verify_transcript(md, sum(m for _, m in chunks))
        lec.duration_min = sum(m for _, m in chunks)
        return md


def study_pack_job(db: Session, provider: AiProvider | None, payload: dict) -> None:
    lec = db.get(Lecture, payload["lecture_id"])
    if not lec or lec.status == "ready":
        return
    user = db.get(User, lec.user_id)
    assert user
    run = run_goal(db, provider, user, "study_pack", f"pack-run:{lec.id}", lec.id)
    db.refresh(lec)
    if run.status == "failed" and run.error == "provider_error":
        raise RuntimeError("provider_error")  # let the queue retry with backoff
