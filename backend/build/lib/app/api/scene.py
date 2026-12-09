"""Note canvas: a list of objects the student places on a 4:3 board (coordinates are fractions 0..1).
Tools: pen and highlighter (marker) strokes with a chosen colour, thickness and opacity, arrows, rectangles, ellipses, text, frames, comments, and 3D models from the library.
Everything is validated and clamped on the server; a 3D object may only point at a published library model the student's faculty can see."""
from __future__ import annotations
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ..models import LibraryItem, Note, NoteImage, User
from .deps import current_user, get_db
from .library import _visible

router = APIRouter(prefix="/api")
MAX_OBJECTS = 120
MAX_MODELS = 6
MAX_POINTS = 150
MAX_REPLIES = 20
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _c(v: float) -> float:
    return min(1.0, max(0.0, float(v)))


class Reply(BaseModel):
    id: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field("", max_length=300)
    at: str = Field("", max_length=32)


class Obj(BaseModel):
    id: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    type: Literal["stroke", "marker", "arrow", "rect", "ellipse", "text", "frame", "comment", "model3d", "image"]
    x: float = 0.1
    y: float = 0.1
    w: float = 0.2
    h: float = 0.2
    color: str = "#10202f"
    width: float = 2.5                       # stroke thickness in board pixels (pen and marker; arrow line)
    alpha: float = 1.0                       # 0.05..1: the highlighter is a wide, see-through stroke
    text: str = Field("", max_length=300)
    points: list[list[float]] = []
    item_id: int | None = None
    image_id: int | None = None                # "image": a sticker already stored in THIS note (it counts toward quota when added)
    replies: list[Reply] = Field([], max_length=MAX_REPLIES)    # "comment" only: a thread under the note
    resolved: bool = False                                       # "comment" only
    z: Literal["above", "below"] = "above"     # 3D models only: above or below the drawing layer

    @field_validator("color")
    @classmethod
    def _col(cls, v: str) -> str:
        if not _COLOR.match(v):
            raise ValueError("bad_color")
        return v.lower()


class SceneBody(BaseModel):
    objects: list[Obj] = Field(max_length=MAX_OBJECTS)


def clean(o: Obj) -> dict:
    d = {"id": o.id, "type": o.type, "x": _c(o.x), "y": _c(o.y), "color": o.color, "z": o.z}
    d["w"], d["h"] = min(1.0 - d["x"], max(0.03, _c(o.w))), min(1.0 - d["y"], max(0.03, _c(o.h)))
    if o.type in ("stroke", "marker", "arrow"):
        if len(o.points) > MAX_POINTS or any(len(p) != 2 for p in o.points):
            raise HTTPException(422, "bad_points")
        d["points"] = [[round(_c(p[0]), 4), round(_c(p[1]), 4)] for p in o.points]
        if len(d["points"]) < 2:
            raise HTTPException(422, "bad_points")
        if o.type == "arrow":
            d["points"] = d["points"][:2]
        d["width"] = round(min(24.0, max(1.0, float(o.width))), 2)
        d["alpha"] = round(min(1.0, max(0.05, float(o.alpha))), 2)
    if o.type in ("text", "comment", "frame"):
        d["text"] = " ".join(o.text.split())[:300] if o.type != "text" else o.text.strip()[:300]
    if o.type == "comment":
        seen: set[str] = set()
        d["replies"] = []
        for r in o.replies:
            t = " ".join(r.text.split())[:300]
            if not t or r.id in seen:
                continue
            seen.add(r.id)
            d["replies"].append({"id": r.id, "text": t, "at": r.at or datetime.now(timezone.utc).isoformat(timespec="seconds")})
        d["resolved"] = bool(o.resolved)
    if o.type == "model3d":
        d["item_id"] = o.item_id
    if o.type == "image":
        d["image_id"] = o.image_id
    return d


@router.put("/notes/{note_id}/scene")
def save_scene(note_id: int, body: SceneBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    n = db.get(Note, note_id)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "note_not_found")
    if len({o.id for o in body.objects}) != len(body.objects):
        raise HTTPException(422, "duplicate_id")
    if sum(1 for o in body.objects if o.type == "model3d") > MAX_MODELS:
        raise HTTPException(422, "too_many_models")
    out = []
    for o in body.objects:
        if o.type == "model3d":
            if o.item_id is None:
                raise HTTPException(422, "model_required")
            it = _visible(db, user, o.item_id)
            if it.kind != "model3d":
                raise HTTPException(422, "not_a_model")
        if o.type == "image":
            im = db.get(NoteImage, o.image_id) if o.image_id is not None else None
            if not im or im.note_id != n.id:
                raise HTTPException(422, "image_not_in_note")
        out.append(clean(o))
    n.scene = out
    db.commit()
    return {"id": n.id, "scene": out}
