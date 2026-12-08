"""Load the seed library: open sources whose licence was read on the source page itself.

A manifest lists each file with its title, publisher, year, URL, licence and credit line. Loading creates a
**draft** source per file, so nothing reaches a student until an admin publishes it. A file whose licence is not
allowed is skipped with its reason instead of stopping the run: adding a source must never need a code change.

    python -m app.knowledge.seed --admin-phone 01000000000 [--manifest PATH]
"""
from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import User
from . import licences
from .sources import SourceError, create_source

DEFAULT_MANIFEST = pathlib.Path(__file__).resolve().parents[2] / "eval" / "kb_seed" / "manifest.json"


def read_manifest(path: str | pathlib.Path | None = None) -> tuple[pathlib.Path, list[dict[str, Any]]]:
    """Return the manifest's directory and its entries. A missing or malformed manifest is an error, not an empty run."""
    mf = pathlib.Path(path) if path else DEFAULT_MANIFEST
    data = json.loads(mf.read_text(encoding="utf-8"))
    entries = data.get("sources") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("manifest_missing_sources")
    return mf.parent, entries


def load_seed(db: Session, admin: User, path: str | pathlib.Path | None = None) -> dict[str, Any]:
    """Create one draft source per manifest entry. Returns what was created and what was refused, with reasons."""
    root, entries = read_manifest(path)
    created, skipped = [], []
    for e in entries:
        try:
            text = (root / str(e.get("file", ""))).read_text(encoding="utf-8")
        except OSError:
            skipped.append({"file": e.get("file"), "reason": "file_missing"})
            continue
        try:
            src = create_source(
                db, admin, title=str(e.get("title", "")), text=text, licence=str(e.get("licence", "")),
                attribution=str(e.get("attribution", "")), url=str(e.get("url", "")),
                authors=str(e.get("authors", "")), publisher=str(e.get("publisher", "")),
                edition=str(e.get("edition", "")), year=e.get("year"), language=str(e.get("language", "ar")),
                kind=str(e.get("kind", "reference")), faculties=list(e.get("faculties") or ["*"]),
                subjects=list(e.get("subjects") or []), notes=str(e.get("note", "")),
            )
        except SourceError as err:
            skipped.append({"file": e.get("file"), "reason": err.code})
            continue
        count = getattr(src, "chunks", None)
        created.append({"id": src.id, "title": src.title, "licence": src.licence, "status": src.status,
                        "chunks": count if isinstance(count, int) else (len(count) if count is not None else None)})
    db.commit()
    return {"created": created, "skipped": skipped, "manifest": str(root)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Load the seed library as draft sources.")
    ap.add_argument("--admin-phone", required=True, help="phone of an existing admin account")
    ap.add_argument("--manifest", default=None)
    a = ap.parse_args()
    from ..core import db as dbm

    s = dbm.new_session()
    try:
        admin = s.scalars(select(User).where(User.phone == a.admin_phone)).first()
        if not admin or admin.role != "admin":
            print("no admin with that phone")
            return 2
        out = load_seed(s, admin, a.manifest)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        for c in out["created"]:
            print(f"draft #{c['id']}: {c['title']} ({c['licence']}) — publish it from the admin screen")
        return 0
    finally:
        s.close()


if __name__ == "__main__":
    raise SystemExit(main())
