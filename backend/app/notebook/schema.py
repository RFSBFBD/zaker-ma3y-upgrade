"""The notebook document schema, version 1.

This module is the persistence contract, not a copy of any Angular component. A notebook is a
versioned JSON document (`nibras.notebook/v1`) with independent elements: text, headings, lists,
pen/highlighter strokes, images, stickers, 3D models, shapes, tables, sticky notes, cards and
references. Each element carries its own id, geometry, layer, content, style, timestamps and
source references, so a second client (or the AI indexer) can read the same notebook without
knowing anything about the editor that wrote it.

Two rules are enforced here rather than trusted from the client:

* **No binary payloads.** An element may point at a stored asset by id and version; it may never
  carry the asset itself. Any `data:` URI, or any long base64-looking string, is refused.
* **Bounded documents.** Element count, point count, text length, reference count and total
  serialised size are all capped, so one document cannot turn into a JSONB bomb.

Nothing in this module touches the database. Validation is pure, which is what makes it testable
and reusable by the AI extraction pipeline later.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_ID = "nibras.notebook/v1"
SCHEMA_VERSION = 2
SUPPORTED_VERSIONS = (1, 2)     # version 1 documents are still accepted and read as a single page

MAX_DOC_BYTES = 1_500_000     # serialised document; 3D assets are never inside it
MAX_ELEMENTS = 2_000
MAX_ASSETS = 500
MAX_PAGES = 100
MAX_TEXT = 20_000             # one text element
MAX_POINTS = 4_000            # one stroke
MAX_REFS = 20                 # one element
MAX_META_KEYS = 40
MAX_STRING = 500              # any other string in the document
MAX_ASSET_ID = 2_000_000_000

_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_B64 = re.compile(r"^[A-Za-z0-9+/=\s]{2048,}$")

ElementType = Literal[
    "text", "heading", "paragraph", "list",
    "stroke", "highlighter",
    "image", "sticker", "sticker3d",
    "model3d", "model_scene",
    "arrow", "line", "shape",
    "table", "sticky", "card", "annotation",
    "reference", "lecture_excerpt",
]
ELEMENT_TYPES: tuple[str, ...] = ElementType.__args__  # type: ignore[attr-defined]

# Which element types must carry what. Anything not listed here is refused at validation time, so
# a client cannot invent a type the server will happily store and no other client can read.
_TEXTUAL = {"text", "heading", "paragraph", "list", "sticky", "card", "table", "reference", "lecture_excerpt", "annotation"}
_STROKED = {"stroke", "highlighter", "arrow", "line"}
_IMAGED = {"image", "sticker"}
_MODELLED = {"model3d", "model_scene", "sticker3d"}

RefKind = Literal["library_asset", "note_image", "lecture", "medical_source", "upload"]


class SchemaError(ValueError):
    """A document the server refuses to store, with the code the client shows."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.message = message or code


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Geometry(BaseModel):
    """Position and size as fractions of the board/page, so the same document opens on any screen."""

    model_config = ConfigDict(extra="forbid")
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)
    rotation: float = Field(default=0.0, ge=-180.0, le=180.0)
    scale: float = Field(default=1.0, gt=0.05, le=20.0)

    @model_validator(mode="after")
    def _inside(self) -> "Geometry":
        if self.x + self.w > 1.000001 or self.y + self.h > 1.000001:
            raise ValueError("geometry_outside_board")
        return self


class SourceRef(BaseModel):
    """A pointer to something this element came from. `version` pins library assets."""

    model_config = ConfigDict(extra="forbid")
    kind: RefKind
    id: int = Field(ge=1, le=MAX_ASSET_ID)
    version: int | None = Field(default=None, ge=1, le=1_000_000)


class Camera(BaseModel):
    """A restorable 3D view. Stored, not yet interpreted (phase E fills in the behaviour)."""

    model_config = ConfigDict(extra="forbid")
    position: list[float] = Field(default_factory=list, max_length=3)
    target: list[float] = Field(default_factory=list, max_length=3)
    zoom: float = Field(default=1.0, gt=0.01, le=100.0)

    @field_validator("position", "target")
    @classmethod
    def _finite(cls, v: list[float]) -> list[float]:
        if v and len(v) != 3:
            raise ValueError("camera_vector_has_three_numbers")
        if any(abs(x) > 1e6 for x in v):
            raise ValueError("camera_out_of_range")
        return v


class StructureNote(BaseModel):
    """One note attached to a structure of a 3D element.

    `structure_id` is the atlas key and is what survives a model upgrade. `mesh` is the raw mesh name the model
    reported, kept so a note stays readable on a model the atlas does not cover yet. Both may be present; the key
    wins when the atlas can resolve it.
    """

    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=_ID.pattern, min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    structure_id: str | None = Field(default=None, max_length=80)
    mesh: str | None = Field(default=None, max_length=80)
    # The spot on the model the note points at, in the model's own coordinate space. Camera-independent and
    # stable across a reload; it survives a model version swap as long as the model keeps its own axes.
    point: list[float] | None = None
    at: str | None = Field(default=None, max_length=40)

    @field_validator("point")
    @classmethod
    def _point3(cls, v: list[float] | None) -> list[float] | None:
        if v is None:
            return None
        if len(v) != 3:
            raise ValueError("point_has_three_numbers")
        if any(abs(float(n)) > 1e6 for n in v):
            raise ValueError("point_out_of_range")
        return [round(float(n), 5) for n in v]

    @field_validator("structure_id")
    @classmethod
    def _key(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", v):
            raise ValueError("bad_structure_key")
        return v


class Content(BaseModel):
    """Type-specific payload. Optional everywhere, required per type by `Element`."""

    model_config = ConfigDict(extra="forbid")
    text: str | None = None
    points: list[list[float]] | None = None      # stroke/highlighter/arrow/line, fractions 0..1
    color: str | None = None
    width: float | None = Field(default=None, ge=0.1, le=64.0)
    alpha: float | None = Field(default=None, ge=0.01, le=1.0)
    asset_id: int | None = Field(default=None, ge=1, le=MAX_ASSET_ID)
    asset_version: int | None = Field(default=None, ge=1, le=1_000_000)
    camera: Camera | None = None
    structure: str | None = Field(default=None, max_length=80)          # the raw mesh name the model reported (fallback)
    structure_id: str | None = Field(default=None, max_length=80)       # the atlas structure key, stable across model versions
    systems: list[str] | None = Field(default=None, max_length=40)      # visible systems
    hidden: list[str] | None = Field(default=None, max_length=400)
    isolated: list[str] | None = Field(default=None, max_length=40)
    annotations: list[StructureNote] | None = Field(default=None, max_length=200)  # notes pinned to structures
    meta: dict[str, str | int | float | bool] | None = None             # small scalars only

    @field_validator("text")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        if v is not None and len(v) > MAX_TEXT:
            raise ValueError("text_too_long")
        return v

    @field_validator("structure_id")
    @classmethod
    def _structure_key(cls, v: str | None) -> str | None:
        """An atlas key, not a mesh name: lowercase, dots for nesting. The server does not require the key to exist
        yet (an atlas may be imported after the notes), but it must be a key shape so two clients agree."""
        if v is None:
            return None
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", v):
            raise ValueError("bad_structure_key")
        return v

    @field_validator("color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        if v is not None and not _COLOR.match(v):
            raise ValueError("bad_color")
        return v.lower() if v else v

    @field_validator("points")
    @classmethod
    def _points(cls, v: list[list[float]] | None) -> list[list[float]] | None:
        if v is None:
            return None
        if len(v) > MAX_POINTS:
            raise ValueError("too_many_points")
        out: list[list[float]] = []
        for p in v:
            if not isinstance(p, list) or not 2 <= len(p) <= 3:
                raise ValueError("bad_point")
            if any(not isinstance(n, (int, float)) or n != n or abs(n) > 1e6 for n in p):
                raise ValueError("bad_point")
            out.append([round(float(n), 5) for n in p])
        return out

    @field_validator("meta")
    @classmethod
    def _meta(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        if len(v) > MAX_META_KEYS:
            raise ValueError("too_many_meta_keys")
        for k, val in v.items():
            if len(str(k)) > 40 or isinstance(val, (dict, list)):
                raise ValueError("bad_meta")
            if isinstance(val, str) and len(val) > MAX_STRING:
                raise ValueError("bad_meta")
        return v


class Style(BaseModel):
    """Visual properties only. Keys are bounded, values are scalars."""

    model_config = ConfigDict(extra="forbid")
    font_size: float | None = Field(default=None, gt=0, le=400)
    font_weight: int | None = Field(default=None, ge=100, le=900)
    align: Literal["start", "center", "end", "justify"] | None = None
    color: str | None = None
    background: str | None = None
    opacity: float | None = Field(default=None, ge=0.01, le=1.0)
    stroke_dash: Literal["solid", "dashed", "dotted"] | None = None
    # Text marks and layout. Additive: an old document without them is still valid and renders as before.
    font_style: Literal["normal", "italic"] | None = None
    underline: bool | None = None
    strike: bool | None = None
    line_height: float | None = Field(default=None, ge=0.8, le=3.0)
    dir: Literal["auto", "rtl", "ltr"] | None = None

    @field_validator("color", "background")
    @classmethod
    def _hex(cls, v: str | None) -> str | None:
        if v is not None and not _COLOR.match(v):
            raise ValueError("bad_color")
        return v.lower() if v else v


class Element(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=_ID.pattern, min_length=1, max_length=40)
    type: ElementType
    geometry: Geometry
    z: int = Field(default=0, ge=-100_000, le=100_000)
    locked: bool = False
    group_id: str | None = Field(default=None, pattern=_ID.pattern, max_length=40)
    content: Content = Field(default_factory=Content)
    style: Style = Field(default_factory=Style)
    refs: list[SourceRef] = Field(default_factory=list, max_length=MAX_REFS)
    created_at: str = Field(default_factory=now_iso, max_length=40)
    updated_at: str = Field(default_factory=now_iso, max_length=40)
    # Filled by the server from the session; a client that sends a different value is refused.
    owner_id: int | None = Field(default=None, ge=1, le=MAX_ASSET_ID)

    @model_validator(mode="after")
    def _per_type(self) -> "Element":
        c = self.content
        if self.type in _TEXTUAL and not (c.text or "").strip():
            raise ValueError("text_required")
        if self.type in _STROKED:
            if not c.points or len(c.points) < 2:
                raise ValueError("points_required")
            if c.width is None:
                raise ValueError("width_required")
        if self.type == "shape" and c.color is None:
            raise ValueError("color_required")
        if self.type in _IMAGED and not [r for r in self.refs if r.kind in ("library_asset", "note_image", "upload")]:
            raise ValueError("image_ref_required")
        if self.type in _MODELLED:
            if c.asset_id is None or c.asset_version is None:
                raise ValueError("model_asset_and_version_required")
            if c.points:
                raise ValueError("model_geometry_never_inline")
        return self


class Page(BaseModel):
    """Page mode. Sizes are logical points; the editor maps them to the board."""

    model_config = ConfigDict(extra="forbid")
    size: Literal["a4", "a5", "letter", "custom"] = "a4"
    width_pt: float = Field(default=595.0, gt=50, le=5000)
    height_pt: float = Field(default=842.0, gt=50, le=5000)
    background: str = Field(default="plain", max_length=20)
    margin_pt: float = Field(default=36.0, ge=0, le=200)


class AssetRef(BaseModel):
    """A declared asset reference for the whole document (used by the asset/AI layers)."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["library_asset", "note_image", "upload"] = "library_asset"
    id: int = Field(ge=1, le=MAX_ASSET_ID)
    version: int = Field(default=1, ge=1, le=1_000_000)


class PageBlock(BaseModel):
    """One page of a multi-page notebook.

    Version 1 documents keep their elements at the top level and are read as a single page; version 2 carries
    one block per page, so adding a page never rewrites the others and a page can be deleted on its own.
    """

    model_config = ConfigDict(extra="forbid")
    id: str = Field(default="p1", pattern=_ID.pattern, max_length=40)
    size: Literal["canvas", "a4", "a5", "letter", "custom"] = "a4"
    width_pt: float = Field(default=595.0, gt=50, le=5000)
    height_pt: float = Field(default=842.0, gt=50, le=5000)
    background: str = Field(default="plain", max_length=20)
    margin_pt: float = Field(default=36.0, ge=0, le=200)
    elements: list[Element] = Field(default_factory=list, max_length=MAX_ELEMENTS)


class NotebookDocument(BaseModel):
    """One notebook, in the only format the server stores."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_id: str = Field(default=SCHEMA_ID, alias="schema")
    schema_version: int = SCHEMA_VERSION
    mode: Literal["canvas", "page"] = "canvas"
    page: Page | None = None
    elements: list[Element] = Field(default_factory=list, max_length=MAX_ELEMENTS)   # version 1 only
    pages: list[PageBlock] = Field(default_factory=list, max_length=MAX_PAGES)       # version 2
    assets: list[AssetRef] = Field(default_factory=list, max_length=MAX_ASSETS)
    meta: dict[str, str | int | float | bool] = Field(default_factory=dict)

    @field_validator("schema_id")
    @classmethod
    def _schema(cls, v: str) -> str:
        if v != SCHEMA_ID:
            raise ValueError("unsupported_schema")
        return v

    @field_validator("schema_version")
    @classmethod
    def _version(cls, v: int) -> int:
        if v not in SUPPORTED_VERSIONS:
            raise ValueError("unsupported_schema_version")
        return v

    @field_validator("meta")
    @classmethod
    def _meta(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(v) > MAX_META_KEYS:
            raise ValueError("too_many_meta_keys")
        for k, val in v.items():
            if len(str(k)) > 40 or isinstance(val, (dict, list)):
                raise ValueError("bad_meta")
            if isinstance(val, str) and len(val) > MAX_STRING:
                raise ValueError("bad_meta")
        return v

    @model_validator(mode="after")
    def _unique_ids(self) -> "NotebookDocument":
        if self.schema_version == 2:
            if self.elements:
                raise ValueError("elements_belong_to_pages")
            if not self.pages:
                self.pages = [PageBlock(size="canvas" if self.mode == "canvas" else "a4")]
            if self.mode == "canvas" and len(self.pages) != 1:
                raise ValueError("canvas_has_one_page")
        elif self.pages:
            raise ValueError("pages_need_schema_version_2")
        seen: set[str] = set()
        for e in self.iter_elements():
            if e.id in seen:
                raise ValueError("duplicate_element_id")
            seen.add(e.id)
        if self.mode == "page" and self.page is None:
            self.page = Page()
        return self

    def iter_elements(self) -> list[Element]:
        """Every element in the document, whichever version wrote it."""
        if self.schema_version == 2:
            out: list[Element] = []
            for p in self.pages:
                out.extend(p.elements)
            return out
        return list(self.elements)


def _walk_strings(node: Any, path: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(node, str):
        out.append((path, node))
    elif isinstance(node, dict):
        for k, v in node.items():
            out += _walk_strings(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += _walk_strings(v, f"{path}[{i}]")
    return out


def validate_document(raw: Any, *, owner_id: int | None = None) -> NotebookDocument:
    """Validate a client document and return the canonical model.

    Raises `SchemaError` with a stable code for every refusal; nothing is stored unless this passes.
    """
    if not isinstance(raw, dict):
        raise SchemaError("document_not_an_object")
    try:
        encoded = json.dumps(raw, ensure_ascii=False).encode()
    except (TypeError, ValueError):
        raise SchemaError("document_not_json")
    if len(encoded) > MAX_DOC_BYTES:
        raise SchemaError("document_too_large")
    try:
        doc = NotebookDocument.model_validate(raw)
    except Exception as e:  # pydantic ValidationError, kept as one code for the client
        raise SchemaError("invalid_document", _first_error(e)) from e
    for path, value in _walk_strings(doc.model_dump(by_alias=True, mode="json")):
        if value.startswith("data:"):
            raise SchemaError("inline_binary_not_allowed", path)
        if _B64.match(value):
            raise SchemaError("inline_binary_not_allowed", path)
        if len(value) > MAX_TEXT:
            raise SchemaError("string_too_long", path)
    if owner_id is not None:
        for e in doc.iter_elements():
            if e.owner_id is not None and e.owner_id != owner_id:
                raise SchemaError("owner_mismatch", e.id)
            e.owner_id = owner_id
    return doc


def _first_error(e: Exception) -> str:
    """One short, non-sensitive reason from a pydantic error tree."""
    errors = getattr(e, "errors", None)
    if callable(errors):
        try:
            first = errors()[0]
            loc = ".".join(str(x) for x in first.get("loc", ()))[:120]
            msg = str(first.get("msg", ""))[:160]
            return f"{loc}: {msg}" if loc else msg
        except Exception:  # noqa: BLE001 - a bad error tree must not mask the refusal
            return str(e)[:200]
    return str(e)[:200]


def dump_document(doc: NotebookDocument) -> dict[str, Any]:
    """The stored form: JSON-safe, canonical, with the server-owned owner id filled in."""
    return doc.model_dump(by_alias=True, mode="json", exclude_none=True)


def document_stats(doc: NotebookDocument) -> tuple[int, int]:
    """(serialised bytes, element count) — both are stored and capped."""
    payload = dump_document(doc)
    return len(json.dumps(payload, ensure_ascii=False).encode()), len(doc.iter_elements())


def asset_refs(doc: NotebookDocument) -> dict[str, set[int]]:
    """Every library asset / note image / lecture the document points at, by kind."""
    out: dict[str, set[int]] = {"library_asset": set(), "note_image": set(), "lecture": set(),
                               "medical_source": set(), "upload": set()}
    for a in doc.assets:
        out[a.kind].add(a.id)
    for e in doc.iter_elements():
        for r in e.refs:
            out[r.kind].add(r.id)
        # An element that pins one of the student's own uploads declares it with an `upload` ref, and that is what
        # decides the class: a model element pointing at my own upload must not be checked as a library item.
        if e.content.asset_id and any(r.kind == "upload" for r in e.refs):
            out["upload"].add(e.content.asset_id)
        elif e.type in _MODELLED and e.content.asset_id:
            out["library_asset"].add(e.content.asset_id)
    return out


def empty_document(mode: str = "canvas") -> dict[str, Any]:
    """A fresh, valid document, so a client can create a notebook without inventing a shape."""
    return dump_document(NotebookDocument(mode=mode))  # type: ignore[arg-type]
