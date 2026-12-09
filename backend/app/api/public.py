"""What a visitor who is not signed in may read: the admin's contact number, and nothing else.

The landing page used to carry the WhatsApp number in the build (``environment.supportPhone``), so changing it meant
a rebuild and a second place to keep in step with the setting the rest of the app reads. This endpoint exposes that
one value so every screen — landing, the lock card, the phone-confirmation card — reads the same source.
"""
from __future__ import annotations
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .deps import get_db
from ..core.settings_store import get_setting

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/contact")
def contact(db: Session = Depends(get_db)) -> dict:
    """The number the admin set for unlocking and support. Empty when they have not set one yet."""
    return {"whatsapp_number": get_setting(db, "whatsapp_number")}
