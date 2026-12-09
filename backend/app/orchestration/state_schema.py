"""Typed step outputs for the bounded agent. Every tool declares exactly which keys it may add to the run state and their types.
An output with an unknown key or a wrong type fails the step closed (bad_step_output) instead of drifting into later steps.
This validates shape only: it does not make the content correct."""
from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, ValidationError


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class NChars(_Out):
    n_chars: int


class NSegs(_Out):
    n_segs: int


class Empty(_Out):
    pass


class CacheOut(_Out):
    cached: bool
    pack: Optional[dict[str, Any]] = None


class Est(_Out):
    est_cost: float
    # A long lecture is studied in slices: which windows this run covers, and whether another slice is still waiting.
    win_from: Optional[int] = None
    win_to: Optional[int] = None
    more: Optional[bool] = None


class PackPersisted(_Out):
    saved: Optional[bool] = None
    more: Optional[bool] = None
    win_to: Optional[int] = None


class PackOut(_Out):
    pack: Optional[dict[str, Any]]


class VerifyPackOut(_Out):
    needs_repair: bool
    repair_reason: Optional[str] = None
    weak: Optional[int] = None


class RepairOut(_Out):
    pack: dict[str, Any]
    repaired: bool


class Hits(_Out):
    hits: list[int]
    # What the question is really about when the asked concept has no support of its own: the topic it belongs to,
    # the nearest topic, or the lecture as a whole. The page tells the student which one it got.
    anchor: Optional[str] = None
    anchor_kind: Optional[str] = None


class AnswerOut(_Out):
    answer: Optional[dict[str, Any]]


class ExternalOut(_Out):
    external: Optional[dict[str, Any]]


class VerifyAnswerOut(_Out):
    cross: Optional[bool] = None
    support: Optional[float] = None


class Judged(_Out):
    judged: bool


class QuizOut(_Out):
    quiz: Optional[dict[str, Any]]


class Support(_Out):
    support: float


class QuizItemOut(_Out):
    quiz_item_id: int


class CardsOut(_Out):
    cards: list[dict[str, Any]]


class KeptOut(_Out):
    kept: int
    support: float


class WindowsOut(_Out):
    """Auto cards: the segment numbers per window, and what the cards are anchored on (the lecture)."""
    windows: list[list[int]]
    anchor: str
    anchor_kind: str


class AutoCardsOut(_Out):
    cards_made: int


class PassagesOut(_Out):
    passages: list[dict[str, Any]]


class WebAnswerOut(_Out):
    web_answer: dict[str, Any]


class SavedOut(_Out):
    saved: int


class RefsOut(_Out):
    """Medical knowledge: the references offered to the model, by their short label."""
    refs: dict[str, dict[str, Any]]


class SourcedOut(_Out):
    sourced: dict[str, Any]


class VerifiedOut(_Out):
    verified: dict[str, Any]


class RefsPrevOut(_Out):
    """«بسّطها أكتر»: the references the answer already cited, and the answer's own sentences."""
    refs: dict[str, dict[str, Any]]
    previous: list[dict[str, Any]]


class SimplifyResultOut(_Out):
    result: dict[str, Any]


SCHEMAS: dict[str, type[_Out]] = {
    "load_lecture": NChars, "segment": NSegs, "cache_lookup": CacheOut, "require_provider": Empty, "estimate_cost": Est,
    "approval_gate": Empty, "generate_pack": PackOut, "verify_pack": VerifyPackOut, "repair_pack": RepairOut, "persist_pack": PackPersisted,
    "retrieve_segments": Hits, "generate_answer": AnswerOut, "verify_answer": VerifyAnswerOut, "verify_cross_language": Judged,
    "persist_answer": Empty, "generate_external": ExternalOut, "persist_external": Empty, "web_search": PassagesOut, "generate_web": WebAnswerOut, "persist_web": Empty, "retrieve_concept": Hits, "generate_quiz": QuizOut, "verify_quiz": Support, "persist_quiz": QuizItemOut,
    "generate_flashcards": CardsOut, "verify_flashcards": KeptOut, "persist_flashcards": SavedOut,
    "retrieve_coverage": WindowsOut, "generate_flashcards_auto": AutoCardsOut,
    "retrieve_sourced": RefsOut, "generate_sourced": SourcedOut, "verify_sourced": VerifiedOut, "persist_sourced": Empty,
    "load_simplify_refs": RefsPrevOut, "generate_simplify": SourcedOut, "verify_simplify": VerifiedOut, "persist_simplify": SimplifyResultOut,
}


def validate_output(tool_name: str, out: dict[str, Any]) -> None:
    """Raise ValueError if the output does not match the tool's declared schema. A skipped step (_skip) must be only that marker."""
    if "_skip" in out:
        if set(out) != {"_skip"} or not isinstance(out["_skip"], str):
            raise ValueError("skip_with_data")
        return
    schema = SCHEMAS.get(tool_name)
    if schema is None:
        raise ValueError("no_schema")
    try:
        schema(**{k: v for k, v in out.items() if not k.startswith("_")})
    except ValidationError as e:
        raise ValueError("bad_output") from e
