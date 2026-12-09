from __future__ import annotations
from sqlalchemy.orm import Session
from ..models import Setting
from .config import DEFAULT_SETTINGS


def get_setting(db: Session, key: str) -> str:
    row = db.get(Setting, key)
    return row.value if row else DEFAULT_SETTINGS[key]


def get_num(db: Session, key: str) -> float:
    return float(get_setting(db, key))


def set_setting(db: Session, key: str, value: str) -> None:
    if key not in DEFAULT_SETTINGS:
        raise KeyError(key)
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    db.flush()


def all_settings(db: Session) -> dict[str, str]:
    return {k: get_setting(db, k) for k in DEFAULT_SETTINGS}
