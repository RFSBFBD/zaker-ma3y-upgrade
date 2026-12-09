"""Create or promote an admin: python -m app.seed_admin 01XXXXXXXXX  (password read from MSP_ADMIN_PASSWORD)."""
from __future__ import annotations
import os
import sys
from sqlalchemy import select

from .core.db import Base, get_engine, session_scope
from .core.security import hash_password, normalize_phone
from .models import User


def main() -> None:
    phone = normalize_phone(sys.argv[1]) if len(sys.argv) > 1 else None
    pw = os.environ.get("MSP_ADMIN_PASSWORD", "")
    if not phone or len(pw) < 12:
        sys.exit("usage: MSP_ADMIN_PASSWORD=<12+ chars> python -m app.seed_admin 01XXXXXXXXX")
    Base.metadata.create_all(get_engine())
    with session_scope() as db:
        u = db.scalar(select(User).where(User.phone == phone))
        if u:
            u.role, u.password_hash = "admin", hash_password(pw)
        else:
            db.add(User(name="Admin", phone=phone, password_hash=hash_password(pw), faculty_id="human-medicine", level=1, stage="other", role="admin"))
    print("admin ready")


if __name__ == "__main__":
    main()
