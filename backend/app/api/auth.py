from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access.service import get_access
from ..core.config import get_settings
from ..core.security import normalize_phone, rate_limit
from ..core.settings_store import get_setting
from ..faculties.registry import FACULTIES, STAGES, faculty_display
from ..identity import service as ident
from ..lectures import storage
from ..models import SessionRow, User
from .deps import COOKIE, check_origin, client_ip, current, get_db

router = APIRouter(prefix="/api")


class SignupBody(BaseModel):
    name: str
    phone: str
    password: str
    faculty_id: str
    faculty_other: str | None = None
    level: int
    stage: str


class LoginBody(BaseModel):
    phone: str
    password: str


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=get_settings().secure_cookies,
                    max_age=ident.SESSION_DAYS * 86400, path="/")


def me_payload(db: Session, user: User, sess: SessionRow) -> dict:
    access = get_access(db, user)
    u = storage.usage(db, user.id)
    return {
        "csrf": sess.csrf,
        "user": {"id": user.id, "name": user.name, "role": user.role, "faculty_id": user.faculty_id,
                 "faculty": faculty_display(user.faculty_id, user.faculty_other), "level": user.level, "stage": user.stage},
        "access": {"state": access.state, "days_left": access.days_left, "reason": access.reason},
        "storage": {**u, "quota_bytes": storage.quota_bytes(db, user)},
        "whatsapp_number": get_setting(db, "whatsapp_number"),
    }


@router.get("/meta")
def meta() -> dict:
    return {
        "faculties": [{"id": f.id, "name": f.name_ar, "free_text": f.free_text_name} for f in FACULTIES.values()],
        "stages": [{"id": k, "name": v} for k, v in STAGES.items()],
        "levels": list(range(1, 8)),
    }


@router.post("/auth/signup", status_code=201)
def signup(body: SignupBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    check_origin(request)
    if not rate_limit(db, f"signup:{client_ip(request)}", 10, 3600):
        db.commit()
        raise HTTPException(429, "rate_limited")
    try:
        user = ident.signup(db, ident.SignupInput(body.name, body.phone, body.password, body.faculty_id, body.faculty_other, body.level, body.stage))
    except ident.SignupError as e:
        db.commit()
        raise HTTPException(422, e.message)
    s = ident.create_session(db, user)
    _set_cookie(response, s.token)
    sess = db.get(SessionRow, __import__("app.core.security", fromlist=["sha256"]).sha256(s.token))
    return me_payload(db, user, sess)  # type: ignore[arg-type]


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    check_origin(request)
    phone = normalize_phone(body.phone) or "bad"
    if not (rate_limit(db, f"login:{phone}", 8, 600) and rate_limit(db, f"loginip:{client_ip(request)}", 30, 600)):
        db.commit()
        raise HTTPException(429, "rate_limited")
    user = ident.authenticate(db, body.phone, body.password)
    if not user:
        db.commit()  # keep the rate-limit event
        raise HTTPException(401, "invalid_credentials")
    s = ident.create_session(db, user)
    _set_cookie(response, s.token)
    from ..core.security import sha256
    return me_payload(db, user, db.get(SessionRow, sha256(s.token)))  # type: ignore[arg-type]


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db), c=Depends(current)) -> None:
    tok = request.cookies.get(COOKIE)
    if tok:
        ident.destroy_session(db, tok)
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(db: Session = Depends(get_db), c=Depends(current)) -> dict:
    return me_payload(db, c[0], c[1])
