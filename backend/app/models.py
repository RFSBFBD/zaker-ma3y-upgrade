from __future__ import annotations
from datetime import date, datetime, timezone
from typing import Any
from sqlalchemy import LargeBinary, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .core.db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    faculty_id: Mapped[str] = mapped_column(String(40))
    faculty_other: Mapped[str | None] = mapped_column(String(80), nullable=True)
    level: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(20))
    role: Mapped[str] = mapped_column(String(10), default="student")
    status: Mapped[str] = mapped_column(String(10), default="trial")  # trial | active | locked
    trial_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    active_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quota_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # admin override of the default quota
    my_subjects: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)  # library subject tags the student follows; None = never chosen
    ai_limits: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)  # admin override: {requests, tokens, blocked}; None = global defaults
    # explicit, off by default: "allow my content to help improve the platform". Retrieval and answering
    # never depend on it; a training dataset may only read a student's rows when this is on (knowledge/training.py).
    ai_training_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    phone_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # new signup waiting for the admin to allow it or to hand over a WhatsApp code
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # student asked to delete: kept DELETED_RETENTION_DAYS, restorable by an admin, then erased
    signup_ip_hash: Mapped[str | None] = mapped_column(String(16), nullable=True)  # short salted-free hash of the signup IP; only used for the admin same-network signal
    created_at: Mapped[datetime] = _ts()


class SessionRow(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    csrf: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Subject(Base):
    __tablename__ = "subjects"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = _ts()


class Lecture(Base):
    __tablename__ = "lectures"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(10))  # audio | text
    audio_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    duration_min: Mapped[float] = mapped_column(Float, default=0)
    # queued | transcribing | needs_ai | processing | awaiting_approval | ready | failed
    status: Mapped[str] = mapped_column(String(20), default="queued")
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    seg_vecs: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)       # segment embeddings (float32), for hybrid retrieval
    seg_vecs_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pack: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(String(120), nullable=True)
    md_bytes: Mapped[int] = mapped_column(Integer, default=0)  # stored Markdown (counts toward quota)
    pack_bytes: Mapped[int] = mapped_column(Integer, default=0)  # derived study pack (counts toward quota)
    cache_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    active_thread_id: Mapped[int | None] = mapped_column(Integer, nullable=True)   # which named chat new questions go to; None = the default chat
    created_at: Mapped[datetime] = _ts()


class Upload(Base):
    """An original file. Kept only until conversion is verified; afterwards only metadata remains."""
    __tablename__ = "uploads"
    __table_args__ = (Index("uploads_user_hash", "user_id", "sha256"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lecture_id: Mapped[int | None] = mapped_column(ForeignKey("lectures.id", ondelete="SET NULL"), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(60))
    # receiving | stored | converting | converted | failed | expired
    status: Mapped[str] = mapped_column(String(12))
    temp_path: Mapped[str | None] = mapped_column(String(300), nullable=True)  # None once the original is deleted
    error: Mapped[str | None] = mapped_column(String(60), nullable=True)
    accept_loss: Mapped[bool] = mapped_column(Boolean, default=False)  # student accepted that images/figures are not kept
    original_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retain_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # failure retention
    partial: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # finished chunk transcripts of a recording, so a retry never pays twice
    created_at: Mapped[datetime] = _ts()


class ChatThread(Base):
    """A named chat inside one lecture. Messages with thread_id NULL belong to the default chat. Private to the student."""
    __tablename__ = "chat_threads"
    id: Mapped[int] = mapped_column(primary_key=True)
    lecture_id: Mapped[int] = mapped_column(ForeignKey("lectures.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = _ts()


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    lecture_id: Mapped[int] = mapped_column(ForeignKey("lectures.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    cites: Mapped[list[int] | None] = mapped_column(JSONB, nullable=True)
    abstained: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(10), default="lecture")   # lecture | external (general knowledge, not checked against the lecture)
    cite_refs: Mapped[list[dict] | None] = mapped_column(JSONB, nullable=True)   # multi-lecture answers: [{g, lecture_id, n, title}]
    web_sources: Mapped[list[dict] | None] = mapped_column(JSONB, nullable=True)   # [{title,url,licence}] when source == "web"
    served_from_cache: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    cache_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the stored answer this message was saved as, or served from
    grounding: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)   # per-sentence attribution: {sentences:[{text,refs,support}], sources:[{number,kind,title,page,licence,attribution}], dropped}
    thread_id: Mapped[int | None] = mapped_column(ForeignKey("chat_threads.id", ondelete="CASCADE"), nullable=True, index=True)   # NULL = default chat
    created_at: Mapped[datetime] = _ts()


class LedgerEntry(Base):
    __tablename__ = "usage_ledger"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(12))  # recording | process | question | repair
    units: Mapped[float] = mapped_column(Float, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    idem_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(10))  # reserved | done | released
    provider: Mapped[str | None] = mapped_column(String(30), nullable=True)
    model: Mapped[str | None] = mapped_column(String(60), nullable=True)
    tokens_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    # who asked for this model call: "user" (a question, quiz or explanation the student triggered) or
    # "background" (processing their lecture: study_pack). The hourly abuse cap counts user calls only.
    source: Mapped[str] = mapped_column(String(12), default="user")
    created_at: Mapped[datetime] = _ts()


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class AiCache(Base):
    __tablename__ = "ai_cache"
    hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    lecture_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _ts()


class RateEvent(Base):
    __tablename__ = "rate_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    key: Mapped[str] = mapped_column(String(120), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10), default="queued", index=True)  # queued | running | done | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    idem_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    created_at: Mapped[datetime] = _ts()


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    goal: Mapped[str] = mapped_column(String(30))
    lecture_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    idem_key: Mapped[str] = mapped_column(String(120), unique=True)
    # running | awaiting_approval | done | abstained | failed
    status: Mapped[str] = mapped_column(String(20), default="running")
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    error: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = _ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentStep(Base):
    __tablename__ = "agent_steps"
    __table_args__ = (UniqueConstraint("run_id", "idx"), Index("agent_steps_run", "run_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)
    tool: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12))  # ok | failed | skipped | paused
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # checkpoint payload
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = _ts()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _ts()


class Mastery(Base):
    """Per-student, per-concept progress (Leitner boxes). Concepts are the validated content-map labels of one lecture."""
    __tablename__ = "mastery"
    __table_args__ = (UniqueConstraint("user_id", "lecture_id", "concept"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lecture_id: Mapped[int] = mapped_column(Integer, index=True)
    concept: Mapped[str] = mapped_column(String(60))
    box: Mapped[int] = mapped_column(Integer, default=0)
    right: Mapped[int] = mapped_column(Integer, default=0)
    wrong: Mapped[int] = mapped_column(Integer, default=0)
    due_at: Mapped[datetime] = _ts()


class QuizItem(Base):
    """One multiple-choice question about a concept of a lecture. The answer key is never sent before the student answers."""
    __tablename__ = "quiz_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lecture_id: Mapped[int] = mapped_column(Integer, index=True)
    concept: Mapped[str] = mapped_column(String(60))
    question: Mapped[str] = mapped_column(String(500))
    options: Mapped[list[Any]] = mapped_column(JSONB)
    answer_idx: Mapped[int] = mapped_column(Integer)
    explanation: Mapped[str] = mapped_column(String(800), default="")
    cites: Mapped[list[Any]] = mapped_column(JSONB)
    answered_idx: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = _ts()


class Note(Base):
    """A student's own notebook page: text plus drawings/pasted images. Private to the owner."""
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lecture_id: Mapped[int | None] = mapped_column(ForeignKey("lectures.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(120), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    scene: Mapped[list[Any]] = mapped_column(JSONB, default=list)   # canvas objects (shapes, text, 3D models); see app/api/scene.py
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class NoteImage(Base):
    __tablename__ = "note_images"
    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[int] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # drawing | image | sticker
    attribution: Mapped[str | None] = mapped_column(Text, nullable=True)  # credit line copied from a library item, shown under the image
    lx: Mapped[float] = mapped_column(Float, default=0.5)      # sticker layout on the note board: centre x,y in 0..1, scale, rotation (degrees)
    ly: Mapped[float] = mapped_column(Float, default=0.5)
    lscale: Mapped[float] = mapped_column(Float, default=1.0)
    lrot: Mapped[float] = mapped_column(Float, default=0.0)
    labels: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list of {x,y,w,h,text}: named regions on a photo/drawing, normalised 0..1
    mime: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = _ts()


class ExamRef(Base):
    """A past exam the student pasted in as reference material. Private to the owner, never pooled across users."""
    __tablename__ = "exam_refs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    lecturer: Mapped[str] = mapped_column(String(80), default="")
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class LibraryItem(Base):
    """An admin-curated educational image or 3D model shared with every student of a faculty. Visible to students only
    when published, which needs an admin review mark. Licence, author and source are required: no item without provenance."""
    __tablename__ = "library_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    faculties: Mapped[list[str]] = mapped_column(JSONB, default=list)  # faculty ids this item is shared with, or ["*"] for all; one stored item, many faculties
    subjects: Mapped[list[str]] = mapped_column(JSONB, default=list)   # subject tags (anatomy, histology, pharmacology...), shared across faculties
    pack_key: Mapped[str | None] = mapped_column(String(80), unique=True, index=True, nullable=True)  # set for items loaded from the built-in pack
    pack_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    topic: Mapped[str] = mapped_column(String(60), default="")
    title: Mapped[str] = mapped_column(String(120))
    title_en: Mapped[str] = mapped_column(String(120), default="")
    kind: Mapped[str] = mapped_column(String(10))                      # image | model3d
    preview_mime: Mapped[str] = mapped_column(String(20))
    preview: Mapped[bytes] = mapped_column(LargeBinary)
    model: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # GLB, model3d only
    source_url: Mapped[str] = mapped_column(String(300))
    author: Mapped[str] = mapped_column(String(200))
    license: Mapped[str] = mapped_column(String(30))
    attribution: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)  # draft | published | retired
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _ts()


class QuotaRequest(Base):
    """A student's ask for more storage. The admin decides; nothing changes until they do."""
    __tablename__ = "quota_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    note: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(12), default="pending")   # pending | done | dismissed
    created_at: Mapped[datetime] = _ts()


class AiProviderRow(Base):
    """An external AI provider the admin configured. The API key is stored encrypted (core/secrets.py) and never returned."""
    __tablename__ = "ai_providers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    kind: Mapped[str] = mapped_column(String(20))              # gemini | cloudflare | openai_compat
    base_url: Mapped[str] = mapped_column(String(200), default="")
    model: Mapped[str] = mapped_column(String(100), default="")
    account_id: Mapped[str] = mapped_column(String(80), default="")   # Cloudflare only
    key_enc: Mapped[str] = mapped_column(Text, default="")
    key_last4: Mapped[str] = mapped_column(String(8), default="")
    key_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # for the rotation reminder
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    role: Mapped[str] = mapped_column(String(10), default="none")      # primary | fallback | none (several fallbacks allowed: tried by priority)
    priority: Mapped[int] = mapped_column(Integer, default=100)        # lower = tried first among fallbacks
    weight: Mapped[int] = mapped_column(Integer, default=100)          # keys at the same priority share traffic in proportion to this
    daily_requests: Mapped[int] = mapped_column(Integer, default=0)    # the provider's own free-tier daily limit as the admin knows it; 0 = unknown
    daily_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # set after a quota/auth failure: skipped until then
    created_at: Mapped[datetime] = _ts()


class AiRoute(Base):
    """Which provider/model handles which task. A missing row means: use the primary provider with its own model."""
    __tablename__ = "ai_routes"
    task: Mapped[str] = mapped_column(String(30), primary_key=True)
    provider_id: Mapped[int | None] = mapped_column(ForeignKey("ai_providers.id", ondelete="SET NULL"), nullable=True)
    model: Mapped[str] = mapped_column(String(100), default="")


class AiCallLog(Base):
    """One external AI attempt: which key/model served it, how long it took, what it cost, and the error CLASS if it
    failed (never prompt text, never the key). The router writes one row per attempt, so the losing side of a race and
    a retry on the same key are both visible: the admin's numbers are the tokens that were really spent."""
    __tablename__ = "ai_call_log"
    __table_args__ = (Index("ix_ai_call_log_provider_created", "provider_id", "created_at"),
                      Index("ix_ai_call_log_user_created", "user_id", "created_at"))
    id: Mapped[int] = mapped_column(primary_key=True)
    task: Mapped[str] = mapped_column(String(30), default="")
    provider: Mapped[str] = mapped_column(String(30), default="")     # the admin's name for the key, so two keys of one vendor are told apart
    model: Mapped[str] = mapped_column(String(100), default="")
    ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(String(40), default="")
    tokens: Mapped[int] = mapped_column(Integer, default=0)           # tokens_in + tokens_out, kept for the older screens
    created_at: Mapped[datetime] = _ts()
    provider_id: Mapped[int | None] = mapped_column(ForeignKey("ai_providers.id", ondelete="SET NULL"), nullable=True)
    lane: Mapped[str] = mapped_column(String(12), default="")         # answer | content | drill | video | admin
    difficulty: Mapped[str] = mapped_column(String(10), default="")   # light | standard | heavy
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)   # whose request spent it
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    raced: Mapped[bool] = mapped_column(Boolean, default=False)       # this call was one side of a race


class Flashcard(Base):
    """A student's question/answer card, scheduled with SM-2. Private to its owner."""
    __tablename__ = "flashcards"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lecture_id: Mapped[int | None] = mapped_column(ForeignKey("lectures.id", ondelete="SET NULL"), nullable=True, index=True)
    front: Mapped[str] = mapped_column(String(500))
    back: Mapped[str] = mapped_column(String(1000))
    source: Mapped[str] = mapped_column(String(10), default="manual")      # manual | ai
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    interval_days: Mapped[int] = mapped_column(Integer, default=0)
    reps: Mapped[int] = mapped_column(Integer, default=0)
    fsrs_state: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fsrs_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stability: Mapped[float | None] = mapped_column(Float, nullable=True)
    difficulty: Mapped[float | None] = mapped_column(Float, nullable=True)
    due_at: Mapped[datetime] = _ts()
    last_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _ts()


class FlashcardReview(Base):
    __tablename__ = "flashcard_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    card_id: Mapped[int] = mapped_column(Integer)
    grade: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _ts()


class StudyEvent(Base):
    """One thing the student did that counts as studying: answering a quiz, marking a concept, reviewing a card. Feeds streak and history."""
    __tablename__ = "study_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))            # concept | card
    lecture_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = _ts()


class SubjectExam(Base):
    """The student's exam date for one of their subjects (drives the planner)."""
    __tablename__ = "subject_exams"
    __table_args__ = (UniqueConstraint("user_id", "subject_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    exam_date: Mapped[date] = mapped_column(Date)


class StudyTask(Base):
    """One planner task. kind=auto tasks are rebuilt by the generator while still open; manual and done tasks are never touched."""
    __tablename__ = "study_tasks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=True)
    lecture_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(160))
    due_date: Mapped[date] = mapped_column(Date)
    priority: Mapped[int] = mapped_column(Integer, default=2)      # 1 low .. 3 high
    minutes: Mapped[int] = mapped_column(Integer, default=30)
    kind: Mapped[str] = mapped_column(String(10), default="manual")  # manual | auto | weak | final
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _ts()


class PasswordReset(Base):
    """Admin-issued one-time code for a student who forgot the password. Only a hash is stored."""
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(10), default="reset", server_default="reset")  # reset | verify
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _ts()


class QaCache(Base):
    """An answer that passed the grounding gate, kept per lecture so the same question is served without a model call.
    Never shared across students: it belongs to the lecture. flagged = a student rated it down, so it is no longer served
    until an admin reviews it (only possible for admin-owned lectures; admins do not see student lectures)."""
    __tablename__ = "qa_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    lecture_id: Mapped[int] = mapped_column(ForeignKey("lectures.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    cites: Mapped[list[int]] = mapped_column(JSONB, default=list)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("lecture_id", "key", name="uq_qa_cache_key"),)


class QaFeedback(Base):
    __tablename__ = "qa_feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rating: Mapped[str] = mapped_column(String(4))      # up | down
    reason: Mapped[str] = mapped_column(String(12), default="")   # wrong | unclear | ""
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("message_id", "user_id", name="uq_qa_feedback_one"),)


class SharedAnswer(Base):
    """A question and answer an admin reviewed on ADMIN-OWNED open-licence source text and chose to share with a faculty.
    Licence, source and credit are required. Starts as draft; only the admin publishes. Never made from a student's lecture."""
    __tablename__ = "shared_answers"
    id: Mapped[int] = mapped_column(primary_key=True)
    faculties: Mapped[list[str]] = mapped_column(JSONB, default=list)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    license: Mapped[str] = mapped_column(String(30))
    attribution: Mapped[str] = mapped_column(String(500))
    source_url: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)   # draft | published | retired
    from_cache_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = _ts()


class MedicalSource(Base):
    """An approved reference the platform may quote: a textbook, guideline or reference text with a licence that
    allows commercial use, a credit line, and a human review. Nothing is quotable until an admin publishes it."""
    __tablename__ = "medical_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    title_en: Mapped[str] = mapped_column(String(200), default="")
    kind: Mapped[str] = mapped_column(String(20), default="textbook")   # textbook | guideline | reference | paper | notes
    authors: Mapped[str] = mapped_column(String(500), default="")
    edition: Mapped[str] = mapped_column(String(60), default="")
    publisher: Mapped[str] = mapped_column(String(200), default="")
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str] = mapped_column(String(400), default="")            # https page the student can open to check it
    licence: Mapped[str] = mapped_column(String(40))                     # one of knowledge.licences.ALLOWED
    attribution: Mapped[str] = mapped_column(String(500))                # the credit line shown under an answer
    language: Mapped[str] = mapped_column(String(8), default="ar")       # ar | en
    faculties: Mapped[list[str]] = mapped_column(JSONB, default=list)    # faculty ids this source serves, or ["*"]
    subjects: Mapped[list[str]] = mapped_column(JSONB, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")                 # admin's own note about the source, never shown to students
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)   # draft | published | retired
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checksum: Mapped[str] = mapped_column(String(64), index=True)        # sha256 of the body text: the same book twice is refused
    chars: Mapped[int] = mapped_column(Integer, default=0)
    chunks: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _ts()


class MedicalChunk(Base):
    """One citable piece of a source: a paragraph or a short group of paragraphs under one heading, with its page.
    Vectors are optional (bge-m3 through the provider the admin configured) and are only a ranking aid."""
    __tablename__ = "medical_chunks"
    __table_args__ = (UniqueConstraint("source_id", "n", name="uq_medical_chunk_n"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("medical_sources.id", ondelete="CASCADE"), index=True)
    n: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(String(200), default="")
    page: Mapped[str] = mapped_column(String(20), default="")
    text: Mapped[str] = mapped_column(Text)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    vecs: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    vecs_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = _ts()


from sqlalchemy import event as _event, text as _text  # noqa: E402


@_event.listens_for(ChatMessage, "before_insert")
def _route_to_active_thread(mapper, connection, target):  # noqa: ANN001
    """Every code path that records a question or answer lands in the lecture's active named chat, without each path knowing about chats."""
    if target.thread_id is None and target.lecture_id is not None:
        target.thread_id = connection.execute(_text("SELECT active_thread_id FROM lectures WHERE id = :i"), {"i": target.lecture_id}).scalar()


class ErrorLog(Base):
    """A real problem the student hit. Holds the technical reason (never lecture or chat content) so the admin can fix it,
    and is marked resolved by the admin, which notifies the student."""
    __tablename__ = "error_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(30))        # upload | convert | ai | client | server
    code: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(300), default="")
    lecture_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    count: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open | resolved
    created_at: Mapped[datetime] = _ts()
    last_at: Mapped[datetime] = _ts()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(300))
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _ts()


class PushSub(Base):
    """A browser/phone the student allowed to receive push notifications (Web Push, free). The endpoint and keys are secrets of that device."""
    __tablename__ = "push_subs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(600), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    fails: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _ts()


class Notebook(Base):
    """A student's learning workspace: one versioned document (see app/notebook/schema.py).

    `document` is the whole notebook in the `nibras.notebook/v1` format; `doc_version` is bumped on every
    stored revision and is the number a client sends back as `base_version`, so a stale editor can never
    overwrite a newer one. History lives in `notebook_versions` (append-only). No binary asset is stored
    here: an element points at a library asset id + version, or at one of the student's own note images.
    """
    __tablename__ = "notebooks"
    __table_args__ = (Index("ix_notebooks_owner_updated", "owner_id", "updated_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120), default="")
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    lecture_id: Mapped[int | None] = mapped_column(ForeignKey("lectures.id", ondelete="SET NULL"), nullable=True)
    faculty_id: Mapped[str] = mapped_column(String(40), default="")   # snapshot at creation; the atlas/AI filters read it
    mode: Mapped[str] = mapped_column(String(8), default="canvas")    # canvas | page
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    doc_version: Mapped[int] = mapped_column(Integer, default=0)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    doc_bytes: Mapped[int] = mapped_column(Integer, default=0)         # counts toward the student's quota
    element_count: Mapped[int] = mapped_column(Integer, default=0)
    last_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)   # the last applied save, for safe replays
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # soft delete: recoverable, stops counting


class NotebookVersion(Base):
    """One stored revision of a notebook document. Append-only: restoring an old version writes a new row."""
    __tablename__ = "notebook_versions"
    __table_args__ = (UniqueConstraint("notebook_id", "version", name="uq_notebook_version"),
                      UniqueConstraint("notebook_id", "request_id", name="uq_notebook_version_request"),
                      Index("ix_notebook_versions_nb_version", "notebook_id", "version"))
    id: Mapped[int] = mapped_column(primary_key=True)
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    doc_bytes: Mapped[int] = mapped_column(Integer, default=0)
    element_count: Mapped[int] = mapped_column(Integer, default=0)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = _ts()


class Asset(Base):
    """One uploaded file behind the asset boundary.

    The bytes live in the asset store (local disk today, an object store later); this row keeps the identity
    the document points at: id, version and checksum. A notebook element stores `asset_id` + `asset_version`,
    so a document stays small and a later asset revision cannot silently change an old drawing.
    """
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("owner_id", "sha256", name="uq_assets_owner_sha"),
                      UniqueConstraint("storage_key", name="uq_assets_storage_key"))
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="image")        # image | model3d
    mime: Mapped[str] = mapped_column(String(60), default="application/octet-stream")
    byte_size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    storage_key: Mapped[str] = mapped_column(String(200))
    # Which storage backend holds these bytes (see app/assets/registry.py). Recorded per asset, so a read never
    # guesses and a move is a row update plus a copy.
    store: Mapped[str] = mapped_column(String(40), default="local", server_default="local")
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = _ts()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ------------------------------------------------------------------ the atlas (phase E)
# A 3D file is not an atlas. These four tables are the minimum an annotation needs: what the organism is, which
# system a structure belongs to, how structures nest, and which mesh names inside one asset represent a structure.
# A structure's stable identity is `key`, so a better model can be uploaded later without breaking an annotation.

class AtlasOrganism(Base):
    """A living thing the atlas covers. A variant (male body, female body, a subspecies) is a row whose
    `variant_of_id` points at its base organism, so a variant never duplicates the systems it shares."""
    __tablename__ = "atlas_organisms"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120), default="")
    domain: Mapped[str] = mapped_column(String(20), default="human")   # human | animal | plant | micro
    variant_of_id: Mapped[int | None] = mapped_column(ForeignKey("atlas_organisms.id", ondelete="SET NULL"), nullable=True)
    faculties: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = _ts()


class AtlasSystem(Base):
    """An anatomical or biological system of one organism. A faculty is not a system: the faculty decides who may
    see an atlas, the system is what the atlas contains."""
    __tablename__ = "atlas_systems"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    organism_id: Mapped[int] = mapped_column(ForeignKey("atlas_organisms.id", ondelete="CASCADE"), index=True)
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120), default="")
    sort: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _ts()


class AtlasStructure(Base):
    """One structure: an organ, a bone, a tissue, a region. `parent_id` nests it (heart > ventricle > wall), and
    `key` is the identity an annotation stores, because a mesh name belongs to one model file and will change."""
    __tablename__ = "atlas_structures"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("atlas_systems.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("atlas_structures.id", ondelete="SET NULL"), nullable=True, index=True)
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120), default="")
    latin: Mapped[str] = mapped_column(String(120), default="")
    sort: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _ts()


class AtlasMeshMap(Base):
    """Which mesh names inside one asset represent one structure. Many meshes per structure, and one mesh may serve
    several structures (a fused block of bone that belongs to two of them is a real case)."""
    __tablename__ = "atlas_mesh_map"
    __table_args__ = (UniqueConstraint("structure_id", "asset_id", "mesh_name", name="uq_atlas_mesh_map"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    structure_id: Mapped[int] = mapped_column(ForeignKey("atlas_structures.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    mesh_name: Mapped[str] = mapped_column(String(120))
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = _ts()
