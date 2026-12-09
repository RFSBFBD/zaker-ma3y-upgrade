from __future__ import annotations
import re
import tempfile
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access.service import can_add_subject, get_access
from ..core.errorlog import SYSTEM_CODES, log_error
from ..core.settings_store import get_num
from ..jobs.queue import enqueue
from ..models import Lecture, Subject, Upload, User, Job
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
    # A locked account is outside its trial, so can_add_subject is False for it too and the student was told «التجربة
    # بتسمح بمادة واحدة بس» — true of the trial, false of their account, and it hides the only thing they can act on.
    # The lock is checked first so the reason they hear is the reason that applies.
    if get_access(db, user).state == "locked":
        raise IngestError("locked")
    if not can_add_subject(db, user):
        raise IngestError("subject_limit")
    s = Subject(user_id=user.id, name=name)
    db.add(s)
    db.flush()
    return s


def ingest(db: Session, user: User, subject_id: int, title: str, data: bytes, accept_loss: bool = False) -> tuple[Lecture, bool]:
    """Bytes in memory (small files, tests). Large uploads arrive through ingest_spooled and never sit in RAM."""
    return ingest_spooled(db, user, subject_id, title, storage.spool_bytes(data), accept_loss)


def ingest_spooled(db: Session, user: User, subject_id: int, title: str, sp: "storage.Spooled", accept_loss: bool = False) -> tuple[Lecture, bool]:
    """Accept an original file already on disk. Returns (lecture, is_new). Nothing is converted here; a job does that.
    The spool file is always either adopted as the upload's file or deleted."""
    try:
        return _ingest_spooled(db, user, subject_id, title, sp, accept_loss)
    except BaseException:
        sp.discard()
        raise


def _ingest_spooled(db: Session, user: User, subject_id: int, title: str, sp: "storage.Spooled", accept_loss: bool) -> tuple[Lecture, bool]:
    access = get_access(db, user)
    if access.state == "locked":
        raise IngestError("locked")
    subject = db.get(Subject, subject_id)
    if not subject or subject.user_id != user.id:
        raise IngestError("subject_not_found")
    if sp.too_big:
        raise IngestError("file_too_large")
    kind = convert.sniff_kind_path(sp.head, sp.path)
    if kind is None or kind == "image":          # photos go through the multi-photo upload, not this one
        raise IngestError("unsupported_type")
    minutes = 0.0
    if kind == "audio":
        minutes = (convert.probe_path(sp.path) or 0) / 60
        if minutes > get_num(db, "max_recording_min"):
            raise IngestError("recording_too_long")
        if access.state == "trial" and minutes > get_num(db, "trial_per_recording_min"):
            raise IngestError("per_recording_cap")
    try:
        up, is_new = storage.reserve_upload(db, user, sp.size, {"pdf": "application/pdf", "text": "text/plain", "audio": "audio/*", "image": "image/*"}.get(kind, "audio/*"), sp.sha)
    except storage.QuotaError as e:
        raise IngestError(e.code) from e
    if not is_new:
        lec = db.get(Lecture, up.lecture_id) if up.lecture_id else None
        if lec:
            sp.discard()
            return lec, False
    lec = Lecture(user_id=user.id, subject_id=subject.id, title=title.strip()[:120] or "محاضرة", source=kind, duration_min=minutes, status="queued")
    db.add(lec)
    db.flush()
    up.lecture_id, up.accept_loss = lec.id, accept_loss
    up.temp_path = storage.adopt_spool(up, sp)
    up.status = "stored"
    enqueue(db, "convert_lecture", {"upload_id": up.id, "lecture_id": lec.id}, f"convert:lec{lec.id}")
    db.flush()
    return lec, True


MAX_IMAGES = 10
AUTO_RETRIES = 3
AUTO_RETRY_SECONDS = (20, 60, 180)


def ingest_images(db: Session, user: User, subject_id: int, title: str, images: list[bytes], accept_loss: bool = False) -> tuple[Lecture, bool]:
    """Several photos (pages, board, handwriting) become ONE lecture. Each photo is checked by its bytes, an identical photo
    is never stored or charged twice, and the photos are deleted once their text is extracted."""
    access = get_access(db, user)
    if access.state == "locked":
        raise IngestError("locked")
    subject = db.get(Subject, subject_id)
    if not subject or subject.user_id != user.id:
        raise IngestError("subject_not_found")
    if not images:
        raise IngestError("unsupported_type")
    if len(images) > MAX_IMAGES:
        raise IngestError("too_many_images")
    mimes = []
    for d in images:
        m = convert.sniff_image(d)
        if not m:
            raise IngestError("unsupported_type")
        mimes.append(m)
    fresh: list[tuple[Upload, bytes]] = []
    existing: Lecture | None = None
    for d, m in zip(images, mimes):
        try:
            up, is_new = storage.reserve_upload(db, user, len(d), m, storage.sha256_bytes(d))
        except storage.QuotaError as e:
            raise IngestError(e.code) from e
        if is_new:
            fresh.append((up, d))
        elif existing is None and up.lecture_id:
            existing = db.get(Lecture, up.lecture_id)
    if not fresh:
        if existing:
            return existing, False
        raise IngestError("unsupported_type")
    lec = Lecture(user_id=user.id, subject_id=subject.id, title=title.strip()[:120] or "صور محاضرة", source="image", duration_min=0, status="queued")
    db.add(lec)
    db.flush()
    for up, d in fresh:
        up.lecture_id, up.accept_loss = lec.id, accept_loss
        up.temp_path = storage.write_temp(up, d)
        up.status = "stored"
    enqueue(db, "convert_lecture", {"upload_id": fresh[0][0].id, "lecture_id": lec.id}, f"convert:lec{lec.id}")
    db.flush()
    return lec, True


def retry_lecture(db: Session, user: User, lecture_id: int, accept_loss: bool = False) -> bool:
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id:
        return False
    if lec.status in ("queued", "transcribing", "processing"):
        # The student pressed "run it now" on a lecture that looks stuck: give it a job even if a minute has not passed.
        return heal_one(db, lec, older_than_seconds=0) is not None
    if lec.status not in ("failed", "needs_ai"):
        return False
    up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id).order_by(Upload.id.desc()))
    if lec.transcript:  # conversion already done: only the study pack is missing
        lec.status, lec.error = "processing", None
        enqueue(db, "study_pack", {"lecture_id": lec.id}, f"pack:{lec.id}:{datetime.now(timezone.utc).timestamp()}")
        return True
    if not up or not up.temp_path:
        return False  # the original is gone (retention ended): the student must upload again
    if lec.source == "image":
        for u in db.scalars(select(Upload).where(Upload.lecture_id == lec.id, Upload.temp_path.is_not(None))):
            u.status, u.error, u.retain_until = "stored", None, None
    up.status, up.error, up.retain_until = "stored", None, None
    if accept_loss:
        up.accept_loss = True  # the student agreed that images are not kept
    lec.status, lec.error = "queued", None
    enqueue(db, "convert_lecture", {"upload_id": up.id, "lecture_id": lec.id}, f"convert:lec{lec.id}:{datetime.now(timezone.utc).timestamp()}")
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
        # Already converted (or the original is gone). Never leave the lecture sitting at "queued" with no job: either
        # the text is there and only the pack job is missing, or the file is lost and the student needs a reason.
        if lec.status in ("queued", "transcribing", "processing"):
            if lec.transcript:
                enqueue(db, "study_pack", {"lecture_id": lec.id}, f"pack:{lec.id}:heal{int(datetime.now(timezone.utc).timestamp())}")
            else:
                _fail_upload(db, up, lec, "upload_lost")
            db.commit()
        return
    user = db.get(User, lec.user_id)
    assert user
    up.status, lec.status = "converting", "transcribing" if lec.source == "audio" else "processing"
    db.commit()
    try:
        md = _to_markdown(db, provider, user, up, lec)
    except convert.ConversionError as e:
        db.rollback()
        auto = int(payload.get("auto", 0))
        if e.code == "provider_error" and auto < AUTO_RETRIES:
            # the AI service hiccuped: try again by itself after a pause, the student only sees "studying it"
            lec.status, lec.error = "processing", None
            nj = enqueue(db, "convert_lecture", {**payload, "auto": auto + 1}, f"convert:lec{lec.id}:auto{auto + 1}")
            nj.run_after = datetime.now(timezone.utc) + timedelta(seconds=AUTO_RETRY_SECONDS[auto])
            db.commit()
            return
        _fail_upload(db, up, lec, e.code, "needs_ai" if e.code == "ai_not_connected" else "failed")
        if e.code in SYSTEM_CODES:
            log_error(db, user.id, "convert", e.code, f"after {auto} automatic retries", lec.id)
        db.commit()
        return
    others = [(i, t, tx) for i, t, tx in db.execute(select(Lecture.id, Lecture.title, Lecture.transcript).where(
        Lecture.user_id == user.id, Lecture.id != lec.id, Lecture.transcript.is_not(None)))]
    dup = similar.find_duplicate(md, others, get_num(db, "dup_similarity"))
    if dup:
        # The text matches another lecture the student already has: the same file again, or the same template
        # with one word changed. The upload is never thrown away for that. It is converted like any other, and
        # the card carries a quiet note instead of an error; the threshold only decides when the note appears.
        lec.error = "similar_content"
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
    if lec.source == "image":
        for other in db.scalars(select(Upload).where(Upload.lecture_id == lec.id, Upload.id != up.id)):
            other.status = "converted"
            storage.delete_original(db, other)
    enqueue(db, "study_pack", {"lecture_id": lec.id}, f"pack:{lec.id}:0")
    db.commit()


def _to_markdown(db: Session, provider: AiProvider | None, user: User, up: Upload, lec: Lecture) -> str:
    assert up.temp_path
    if lec.source == "text":
        with open(up.temp_path, "rb") as f:
            return convert.text_to_md(f.read())
    if lec.source == "pdf":
        return convert.pdf_to_md(up.temp_path, up.accept_loss).md
    if lec.source == "image":
        return _images_to_markdown(db, provider, user, lec)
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
    win_from = int(payload.get("win_from") or 0)
    done_packs = payload.get("done_packs") or []
    args = {"win_from": win_from, "done_packs": done_packs} if (win_from or done_packs) else None
    run = run_goal(db, provider, user, "study_pack", f"pack-run:{lec.id}:w{win_from}", lec.id, args=args)
    db.refresh(lec)
    if run.status == "failed" and run.error == "provider_error":
        raise RuntimeError("provider_error")  # let the queue retry with backoff


def _images_to_markdown(db: Session, provider: AiProvider | None, user: User, lec: Lecture) -> str:
    """One model call per photo. Text already read by an earlier attempt is kept in up.partial, so a retry never pays twice."""
    if provider is None:
        raise convert.ConversionError("ai_not_connected")
    if not hasattr(provider, "ocr_image"):
        raise convert.ConversionError("ocr_not_supported")
    ups = list(db.scalars(select(Upload).where(Upload.lecture_id == lec.id, Upload.temp_path.is_not(None)).order_by(Upload.id)))
    texts: list[str] = []
    for i, up in enumerate(ups, 1):
        if up.partial:
            texts.append(up.partial[0])
            continue
        assert up.temp_path
        est = provider.estimate_cost(1500, 800)
        r = budget.reserve(db, user, "process", 1, est, f"img:{up.id}:{int(datetime.now(timezone.utc).timestamp())}")
        if not r.ok:
            db.commit()
            raise convert.ConversionError(r.reason or "budget")
        db.commit()
        with open(up.temp_path, "rb") as f:
            data = f.read()
        try:
            res = provider.ocr_image(data, up.mime)  # type: ignore[attr-defined]
        except (TransientProviderError, ProviderError) as e:
            budget.release(db, r.id or 0)
            db.commit()
            raise convert.ConversionError("provider_error") from e
        budget.finalize(db, r.id or 0, provider.estimate_cost(res.tokens_in, res.tokens_out), provider.name, provider.model, res.tokens_in, res.tokens_out)
        up.partial = [res.text or ""]
        db.commit()
        texts.append(res.text or "")
    md = "\n\n".join(f"## صفحة {i}\n\n{convert.clean_text(t)}" for i, t in enumerate(texts, 1) if t.strip())
    if len(re.sub(r"^## .*$", "", md, flags=re.M).strip()) < 20:
        raise convert.ConversionError("too_little_text")
    return md


def heal_one(db: Session, lec: Lecture, older_than_seconds: int = 60) -> dict | None:
    """The same repair as heal_stuck, for the one lecture a student just opened. The cron tick only runs every ten
    minutes and heal_stuck waits ten minutes more, so a job lost to a restart left the student staring at "queued" for
    up to twenty minutes with no error. Opening the lecture now fixes it in about a second, and costs one small query."""
    if lec.status not in ("queued", "transcribing", "processing"):
        return None
    created = lec.created_at or datetime.now(timezone.utc)
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created < timedelta(seconds=older_than_seconds):
        return None
    live = db.scalar(select(Job.id).where(Job.status.in_(("queued", "running")),
                                         Job.payload["lecture_id"].astext == str(lec.id)).limit(1))
    if live:
        return None
    stamp = int(datetime.now(timezone.utc).timestamp())
    up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id, Upload.temp_path.is_not(None)).order_by(Upload.id.desc()))
    if lec.transcript:
        enqueue(db, "study_pack", {"lecture_id": lec.id}, f"pack:{lec.id}:heal{stamp}")
        action = "requeued_pack"
    elif up is not None:
        enqueue(db, "convert_lecture", {"upload_id": up.id, "lecture_id": lec.id}, f"convert:lec{lec.id}:heal{stamp}")
        action = "requeued_convert"
    else:
        lec.status, lec.error = "failed", "upload_lost"
        action = "failed_upload_lost"
    db.commit()
    return {"lecture_id": lec.id, "action": action}


def heal_stuck(db: Session, older_than_minutes: int = 10) -> list[dict]:
    """A lecture whose job disappeared (a restart mid-job, an enqueue lost with a rollback) spins on "queued" forever,
    because nothing is left to move it. This gives it a job again, or a reason the student can read."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)
    live = {int(x) for x in db.scalars(select(Job.payload["lecture_id"].astext).where(Job.status.in_(("queued", "running"))))
            if x and str(x).isdigit()}
    fixed: list[dict] = []
    for lec in db.scalars(select(Lecture).where(Lecture.status.in_(("queued", "transcribing", "processing")),
                                                Lecture.created_at < cutoff)):
        if lec.id in live:
            continue
        stamp = int(datetime.now(timezone.utc).timestamp())
        up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id, Upload.temp_path.is_not(None)).order_by(Upload.id.desc()))
        if lec.transcript:
            enqueue(db, "study_pack", {"lecture_id": lec.id}, f"pack:{lec.id}:heal{stamp}")
            fixed.append({"lecture_id": lec.id, "action": "requeued_pack"})
        elif up is not None:
            enqueue(db, "convert_lecture", {"upload_id": up.id, "lecture_id": lec.id}, f"convert:lec{lec.id}:heal{stamp}")
            fixed.append({"lecture_id": lec.id, "action": "requeued_convert"})
        else:
            lec.status, lec.error = "failed", "upload_lost"
            fixed.append({"lecture_id": lec.id, "action": "failed_upload_lost"})
    db.commit()
    return fixed
