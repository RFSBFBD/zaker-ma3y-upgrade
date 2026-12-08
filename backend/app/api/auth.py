from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access.service import get_access
from ..core.config import get_settings
from ..core.security import normalize_phone, rate_limit, sha256
from ..core.settings_store import get_setting
from ..faculties.registry import FACULTIES, STAGES, faculty_display
from ..identity import service as ident
from ..lectures import storage
from ..models import SessionRow, User
from ..orchestration import registry
from ..orchestration.provider import get_image_provider, get_provider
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


class ResetBody(BaseModel):
    phone: str
    code: str
    new_password: str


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
        "capabilities": {"ai": registry.resolve(db, "qa", get_provider) is not None, "illustrations": get_image_provider() is not None, "push": True},
    }


@router.get("/meta")
def meta() -> dict:
    return {
        "faculties": [{"id": f.id, "name": f.name_ar, "free_text": f.free_text_name} for f in FACULTIES.values()],
        "stages": [{"id": k, "name": v} for k, v in STAGES.items()],
        "levels": list(range(1, 8)),
    }


PENDING_SIGNUP = ("تم استلام طلبك. الحساب هيتفتح بعد ما الأدمن يتأكد من رقمك على واتساب، "
                  "وبعدها تسجّل دخول بنفس كلمة السر.")


@router.post("/auth/signup", status_code=202)
def signup(body: SignupBody, request: Request, db: Session = Depends(get_db)) -> dict:
    """Every well-formed signup gets the same answer: 202, no session, no hint whether the number exists.

    The account is opened by the admin confirming the number anyway (require_phone_verification), so
    returning no session here costs the student nothing: he signs in after the approval. A registered
    number and a new one do the same work (the password is hashed before the duplicate check), so the
    status, the body and the timing are identical.
    """
    check_origin(request)
    # Two limits: the network, and the number itself. The number limit is what makes signup useless as a
    # mass "is this phone registered?" oracle.
    #
    # The network limit is a circuit breaker, not a per-student quota. Behind the Pages bridge the address is
    # the student's own, but a shared address (a campus NAT, a carrier gateway, or the bridge itself) turns any
    # per-student number into a cap on the whole platform: ten signups in an hour used to lock signup for
    # everyone. The number limit and the CSRF check are what stop abuse; this only stops a flood.
    phone_key = normalize_phone(body.phone) or ("raw:" + body.phone.strip()[:20])
    if not (rate_limit(db, f"signup:{client_ip(request)}", 300, 3600)
            and rate_limit(db, f"signupphone:{phone_key}", 3, 86400)):
        db.commit()
        raise HTTPException(429, "rate_limited")
    try:
        user = ident.signup(db, ident.SignupInput(body.name, body.phone, body.password, body.faculty_id, body.faculty_other, body.level, body.stage))
    except ident.SignupError as e:
        if e.code != "phone_taken":      # a validation problem (bad phone, weak password, missing faculty)
            db.commit()
            raise HTTPException(422, e.message)
        from ..models import AuditLog
        db.add(AuditLog(actor_id=None, action="signup_duplicate_attempt", detail={"phone_hash": sha256("signup:" + phone_key)[:16]}))
        db.commit()
        return {"status": "pending", "message": PENDING_SIGNUP}
    if get_setting(db, "require_phone_verification") == "1":
        user.phone_pending = True
    user.signup_ip_hash = sha256("ip:" + client_ip(request))[:16]
    db.commit()
    return {"status": "pending", "message": PENDING_SIGNUP}


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    check_origin(request)
    phone = normalize_phone(body.phone) or "bad"
    # Same reasoning as signup: loginip is a flood breaker for a shared address, not a per-student quota, so it
    # must sit far above real traffic. login:{phone} stays tight and is what stops password guessing.
    if not (rate_limit(db, f"login:{phone}", 8, 600) and rate_limit(db, f"loginip:{client_ip(request)}", 600, 600)):
        db.commit()
        raise HTTPException(429, "rate_limited")
    user = ident.authenticate(db, body.phone, body.password)
    if not user:
        db.commit()  # keep the rate-limit event
        raise HTTPException(401, "invalid_credentials")
    if user.deleted_at is not None:
        db.commit()
        raise HTTPException(403, "account_deleted_restorable")
    s = ident.create_session(db, user)
    _set_cookie(response, s.token)
    from ..core.security import sha256
    return me_payload(db, user, db.get(SessionRow, sha256(s.token)))  # type: ignore[arg-type]


@router.post("/auth/reset", status_code=204)
def reset(body: ResetBody, request: Request, db: Session = Depends(get_db)) -> None:
    """Finish an admin-assisted password recovery with the one-time code the admin gave the student."""
    check_origin(request)
    phone = normalize_phone(body.phone) or "bad"
    if not (rate_limit(db, f"reset:{phone}", 5, 600) and rate_limit(db, f"resetip:{client_ip(request)}", 20, 600)):
        db.commit()
        raise HTTPException(429, "rate_limited")
    try:
        ident.reset_password(db, body.phone, body.code, body.new_password)
    except ident.SignupError as e:
        db.commit()  # keep the rate-limit event
        raise HTTPException(422, e.message)


class VerifyBody(BaseModel):
    code: str


@router.post("/me/verify", status_code=204)
def verify_phone(body: VerifyBody, db: Session = Depends(get_db), c=Depends(current)) -> None:
    """Finish signup with the code the admin handed over by WhatsApp."""
    if not rate_limit(db, f"verify:{c[0].id}", 5, 600):
        db.commit()
        raise HTTPException(429, "rate_limited")
    try:
        ident.verify_phone(db, c[0], body.code)
    except ident.SignupError as e:
        db.commit()  # keep the rate-limit event
        raise HTTPException(422, e.message)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db), c=Depends(current)) -> None:
    tok = request.cookies.get(COOKIE)
    if tok:
        ident.destroy_session(db, tok)
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(db: Session = Depends(get_db), c=Depends(current)) -> dict:
    return me_payload(db, c[0], c[1])


class ProfileBody(BaseModel):
    name: str
    faculty_id: str
    faculty_other: str | None = None
    level: int
    stage: str


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


class DeleteBody(BaseModel):
    password: str
    confirm: str


DELETE_PHRASE = "احذف حسابي"


@router.patch("/me/profile")
def update_profile(body: ProfileBody, db: Session = Depends(get_db), c=Depends(current)) -> dict:
    try:
        ident.update_profile(db, c[0], body.name, body.faculty_id, body.faculty_other, body.level, body.stage)
    except ident.SignupError as e:
        raise HTTPException(422, e.message)
    return me_payload(db, c[0], c[1])


@router.post("/me/password", status_code=204)
def change_password(body: PasswordBody, request: Request, db: Session = Depends(get_db), c=Depends(current)) -> None:
    if not rate_limit(db, f"pwchange:{c[0].id}", 5, 600):
        db.commit()
        raise HTTPException(429, "rate_limited")
    try:
        ident.change_password(db, c[0], body.current_password, body.new_password, request.cookies.get(COOKIE))
    except ident.SignupError as e:
        db.commit()  # keep the rate-limit event
        raise HTTPException(422 if e.message != "current_password_wrong" else 403, e.message)


@router.post("/me/delete", status_code=204)
def delete_account(body: DeleteBody, response: Response, db: Session = Depends(get_db), c=Depends(current)) -> None:
    user = c[0]
    if user.role == "admin":
        raise HTTPException(403, "admin_cannot_self_delete")
    if not rate_limit(db, f"acctdel:{user.id}", 5, 600):
        db.commit()
        raise HTTPException(429, "rate_limited")
    if body.confirm.strip() != DELETE_PHRASE:
        db.commit()
        raise HTTPException(422, "confirm_phrase")
    if not ident.verify_password(body.password, user.password_hash):
        db.commit()
        raise HTTPException(403, "current_password_wrong")
    ident.delete_account(db, user)
    response.delete_cookie(COOKIE, path="/")
