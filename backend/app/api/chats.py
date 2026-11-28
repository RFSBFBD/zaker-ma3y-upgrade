"""Named chats inside a lecture: start a new one with a name, list, switch, rename, delete, and export one chat as Markdown.
Everything is the student's own: a chat is reachable only through his own lecture, and no admin route reads chat text.
Id 0 means the default chat (messages with no thread). Chat text costs no quota (only the lecture text does)."""
from __future__ import annotations
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..models import ChatMessage, ChatThread, Lecture, User
from .deps import current_user, get_db

router = APIRouter(prefix="/api")
MAX_CHATS = 30
DEFAULT_TITLE = "المحادثة الأساسية"


class TitleBody(BaseModel):
    title: str = Field(min_length=1, max_length=80)


def _lec(db: Session, user: User, lecture_id: int) -> Lecture:
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id:
        raise HTTPException(404, "not_found")
    return lec


def _thread(db: Session, lec: Lecture, tid: int) -> ChatThread | None:
    if tid == 0:
        return None
    t = db.get(ChatThread, tid)
    if not t or t.lecture_id != lec.id or t.user_id != lec.user_id:
        raise HTTPException(404, "chat_not_found")
    return t


def _title(t: str) -> str:
    t = " ".join(t.split())
    if not t:
        raise HTTPException(422, "bad_title")
    return t[:80]


def _msgs(lec_id: int, tid: int):
    return select(ChatMessage).where(ChatMessage.lecture_id == lec_id, ChatMessage.thread_id.is_(None) if tid == 0 else ChatMessage.thread_id == tid)


def listing(db: Session, lec: Lecture) -> dict:
    counts = dict(db.execute(select(ChatMessage.thread_id, func.count()).where(ChatMessage.lecture_id == lec.id).group_by(ChatMessage.thread_id)).all())
    chats = [{"id": 0, "title": DEFAULT_TITLE, "count": counts.get(None, 0)}]
    for t in db.scalars(select(ChatThread).where(ChatThread.lecture_id == lec.id).order_by(ChatThread.id)):
        chats.append({"id": t.id, "title": t.title, "count": counts.get(t.id, 0)})
    return {"active": lec.active_thread_id or 0, "chats": chats}


@router.get("/lectures/{lecture_id}/chats")
def list_chats(lecture_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return listing(db, _lec(db, user, lecture_id))


@router.post("/lectures/{lecture_id}/chats", status_code=201)
def new_chat(lecture_id: int, body: TitleBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    lec = _lec(db, user, lecture_id)
    if db.scalar(select(func.count()).select_from(ChatThread).where(ChatThread.lecture_id == lec.id)) >= MAX_CHATS:
        raise HTTPException(409, "too_many_chats")
    t = ChatThread(lecture_id=lec.id, user_id=user.id, title=_title(body.title))
    db.add(t); db.flush()
    lec.active_thread_id = t.id                      # a new chat becomes the one new questions go to
    db.commit()
    return listing(db, lec)


@router.put("/lectures/{lecture_id}/chats/{chat_id}/activate")
def activate(lecture_id: int, chat_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    lec = _lec(db, user, lecture_id); t = _thread(db, lec, chat_id)
    lec.active_thread_id = t.id if t else None
    db.commit()
    return listing(db, lec)


@router.patch("/lectures/{lecture_id}/chats/{chat_id}")
def rename(lecture_id: int, chat_id: int, body: TitleBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    lec = _lec(db, user, lecture_id); t = _thread(db, lec, chat_id)
    if not t:
        raise HTTPException(409, "default_chat_cannot_be_renamed")
    t.title = _title(body.title)
    db.commit()
    return listing(db, lec)


@router.delete("/lectures/{lecture_id}/chats/{chat_id}")
def delete_chat(lecture_id: int, chat_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Deleting a named chat removes it and its messages. Deleting the default chat clears its messages (it always exists)."""
    lec = _lec(db, user, lecture_id); t = _thread(db, lec, chat_id)
    if t:
        db.execute(delete(ChatMessage).where(ChatMessage.thread_id == t.id))
        db.delete(t)
        if lec.active_thread_id == t.id:
            lec.active_thread_id = None
    else:
        db.execute(delete(ChatMessage).where(ChatMessage.lecture_id == lec.id, ChatMessage.thread_id.is_(None)))
    db.commit()
    return listing(db, lec)


@router.get("/lectures/{lecture_id}/chats/{chat_id}/messages")
def messages(lecture_id: int, chat_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..models import QaFeedback
    lec = _lec(db, user, lecture_id); _thread(db, lec, chat_id)
    my = {f.message_id: f.rating for f in db.scalars(select(QaFeedback).where(QaFeedback.user_id == user.id))}
    return {"chat": [{"id": m.id, "role": m.role, "content": m.content, "cites": m.cites or [], "abstained": m.abstained, "source": m.source,
                      "cached": bool(m.served_from_cache), "rating": my.get(m.id)} for m in db.scalars(_msgs(lec.id, chat_id).order_by(ChatMessage.id))]}


@router.get("/lectures/{lecture_id}/chats/{chat_id}/export")
def export(lecture_id: int, chat_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    """One chat as a readable Markdown file. Citations are kept as [n] (the lecture segment numbers); general-knowledge answers and
    'not found in the lecture' answers are labelled so the file stays honest outside the app."""
    lec = _lec(db, user, lecture_id); t = _thread(db, lec, chat_id)
    title = t.title if t else DEFAULT_TITLE
    out = [f"# {title}", "", f"المحاضرة: {lec.title}", ""]
    for m in db.scalars(_msgs(lec.id, chat_id).order_by(ChatMessage.id)):
        if m.role == "user":
            out += [f"**سؤال:** {m.content}", ""]
            continue
        out += [f"**إجابة:** {m.content}", ""]
        if m.source == "external":
            out += ["_إجابة من المعرفة العامة، مش متراجعة على المحاضرة._", ""]
        elif m.abstained:
            out += ["_المحاضرة ماكانتش كفاية للإجابة._", ""]
        elif m.cites:
            out += ["المصادر في المحاضرة: " + " ".join(f"[{c}]" for c in m.cites), ""]
    name = "".join(ch for ch in title if ch.isalnum() or ch in " -_").strip().replace(" ", "-")[:40] or "chat"
    return Response("\n".join(out), media_type="text/markdown; charset=utf-8",
                    headers={"content-disposition": f"attachment; filename=chat.md; filename*=UTF-8''{quote(name)}.md", "cache-control": "no-store"})
