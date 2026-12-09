"""Adaptive difficulty from the student's own mastery record (Leitner box + recent misses). Deterministic.
Levels: foundation (recall), application (use the idea), challenge (reasoning / edge cases, still inside the lecture text)."""
from __future__ import annotations

LEVEL_TEXT: dict[str, str] = {
    "foundation": "مستوى السؤال: أساسي. اسأل عن التعريف أو الفكرة الأساسية بشكل مباشر.",
    "application": "مستوى السؤال: تطبيق. اسأل عن استخدام الفكرة في موقف قصير مذكور في المقاطع.",
    "challenge": "مستوى السؤال: تحدي. اسأل سؤال استنتاج أو حالة استثنائية، مع بقاء الإجابة مدعومة بالمقاطع.",
}


def level_for(box: int, wrong: int = 0, right: int = 0) -> str:
    if box <= 1 or (wrong > right and box <= 2):
        return "foundation"
    if box <= 2:
        return "application"
    return "challenge"


def next_concept(items: list[dict]) -> dict | None:
    """items come from learning.mastery.progress(): already sorted due-and-weakest first."""
    if not items:
        return None
    it = items[0]
    if not it["due"] and it["box"] >= 3:
        return {**it, "reason": "all_caught_up", "level": level_for(it["box"], it["wrong"], it["right"])}
    reason = "never_seen" if not it["seen"] else ("missed_recently" if it["wrong"] > it["right"] else "due_for_review")
    return {**it, "reason": reason, "level": level_for(it["box"], it["wrong"], it["right"])}
