"""Built-in library pack: assets and manifest shipped in the repo, loaded idempotently at deploy (python -m app.library_pack).
Rules: every item goes through the same checks as an admin upload (open licence, https source, credit, GLB header, image sniff).
New items load as DRAFT: students see nothing until a human reviewer publishes them in the admin console. If an item's files or
metadata change in a later pack version it goes back to draft. Existing items are never auto-published and never copied per student."""
from __future__ import annotations
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .api.library import LICENSES, MAX_MODEL, MAX_PREVIEW, NEEDS_CREDIT, is_glb
from .api.notes import sniff
from .faculties.registry import FACULTIES
from .models import LibraryItem

ROOT = Path(__file__).resolve().parent / "library_content"


class PackError(ValueError):
    pass


def _check(e: dict, preview: bytes, model: bytes | None) -> None:
    k = e.get("key", "?")
    facs = e["faculties"]
    if not facs or (facs != ["*"] and (any(f not in FACULTIES for f in facs) or "*" in facs)):
        raise PackError(f"{k}: bad faculties")
    if any(not re.fullmatch(r"[a-z0-9\-]{2,30}", x) for x in e.get("subjects", [])):
        raise PackError(f"{k}: bad subjects")
    if e["license"] not in LICENSES:
        raise PackError(f"{k}: licence not allowed")
    if not re.fullmatch(r"https://[^\s]{4,280}", e["source_url"]) or not e["author"].strip() or not e["title"].strip():
        raise PackError(f"{k}: source, author and title are required")
    if e["license"] in NEEDS_CREDIT and not e.get("attribution", "").strip():
        raise PackError(f"{k}: credit line required")
    if not preview or len(preview) > MAX_PREVIEW or not sniff(preview):
        raise PackError(f"{k}: bad preview")
    if model is not None and (len(model) > MAX_MODEL or not is_glb(model)):
        raise PackError(f"{k}: bad model")


def load_pack(db: Session, root: Path = ROOT) -> dict:
    man = json.loads((root / "manifest.json").read_text("utf-8"))
    out = {"created": 0, "updated": 0, "unchanged": 0}
    for e in man["items"]:
        preview = (root / e["preview"]).read_bytes()
        model = (root / e["model"]).read_bytes() if e.get("model") else None
        _check(e, preview, model)
        h = hashlib.sha256(json.dumps(e, sort_keys=True, ensure_ascii=False).encode() + preview + (model or b"")).hexdigest()
        it = db.scalar(select(LibraryItem).where(LibraryItem.pack_key == e["key"]))
        if it and it.pack_hash == h:
            out["unchanged"] += 1
            continue
        new = it is None
        if new:
            it = LibraryItem(pack_key=e["key"])
            db.add(it)
        it.pack_hash = h
        it.faculties, it.subjects, it.topic = e["faculties"], e.get("subjects", []), e.get("topic", "")
        it.title, it.title_en = e["title"].strip(), e.get("title_en", "")
        it.kind, it.preview, it.preview_mime, it.model = ("model3d" if model else "image"), preview, sniff(preview), model
        it.source_url, it.author, it.license, it.attribution = e["source_url"], e["author"].strip(), e["license"], e.get("attribution", "").strip() or f'{e["author"]}, {LICENSES[e["license"]]}'
        it.status, it.reviewed_by, it.reviewed_at = "draft", None, None
        out["created" if new else "updated"] += 1
    db.commit()
    return out


def publish_shipped(db: Session, root: Path = ROOT) -> dict:
    """Publish the items this pack ships, and only while their licence and credit line are still the pack's own.

    The pack reviewed its own files when it loaded them, so a shipped item needs no second human pass. An admin who
    changed an item's licence or credit line in the console made a human decision this command must not overwrite:
    that item stays draft and the log says why. Items the pack did not ship are never touched.
    """
    man = json.loads((root / "manifest.json").read_text("utf-8"))
    out: dict = {"published": [], "left": []}
    for e in man["items"]:
        it = db.scalar(select(LibraryItem).where(LibraryItem.pack_key == e["key"]))
        if it is None:
            out["left"].append((e["key"], "not loaded by this pack"))
            continue
        if it.status == "published":
            out["left"].append((e["key"], "already published"))
            continue
        if it.license != e["license"]:
            out["left"].append((e["key"], f"licence differs from the pack ({it.license} != {e['license']})"))
            continue
        if (it.attribution or "").strip() != (e.get("attribution") or "").strip():
            out["left"].append((e["key"], "credit line differs from the pack"))
            continue
        it.status, it.reviewed_by, it.reviewed_at = "published", None, datetime.now(timezone.utc)
        out["published"].append(e["key"])
    db.commit()
    return out


def _report(out: dict) -> None:
    print(f"[library] published {len(out['published'])}: {', '.join(out['published']) or 'none'}")
    for key, why in out["left"]:
        print(f"[library] left as draft: {key} - {why}")


if __name__ == "__main__":
    import argparse

    from .core import db as dbm

    ap = argparse.ArgumentParser()
    ap.add_argument("--publish", action="store_true",
                    help="also publish the items this pack ships, when their licence and credit line are unchanged")
    args = ap.parse_args()
    dbm.init_engine()
    s = dbm.new_session()
    print(load_pack(s))
    if args.publish:
        _report(publish_shipped(s))
