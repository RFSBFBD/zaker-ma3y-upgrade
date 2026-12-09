"""Create the first admin once; never touch an existing one.

The Render start script runs this on every boot. `app.seed_admin` promotes or resets a phone
unconditionally, which would silently undo a password the admin changed in the console, so the
start script goes through here instead: it seeds only while the platform has no admin at all.
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import select

from . import seed_admin
from .core.db import session_scope
from .models import User


def main() -> None:
    with session_scope() as db:
        if db.scalar(select(User).where(User.role == "admin")):
            print("admin already exists; nothing to do")
            return
    phone = (os.environ.get("MSP_ADMIN_PHONE") or "").strip()
    password = os.environ.get("MSP_ADMIN_PASSWORD") or ""
    if not phone or len(password) < 12:
        print("no admin yet and MSP_ADMIN_PHONE / MSP_ADMIN_PASSWORD are not set; skipping")
        return
    sys.argv = ["seed_admin", phone]
    seed_admin.main()


if __name__ == "__main__":  # pragma: no cover
    main()
