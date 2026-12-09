"""What kind of work a request is, and how heavy it is: the two facts the router routes on.

A **lane** is the family of work, and every lane has its own traffic:

- ``answer``: a student is waiting for an explanation or a question answered.
- ``content``: study material built from a lecture (summary, concept map).
- ``drill``: quiz questions and flashcards.
- ``video``: analysing a recording.
- ``admin``: the platform's own tasks.

Only a lane a student is waiting on may be **raced** (two keys in parallel, first good answer wins): a race costs
tokens on the losing key too, and that is only worth it when a person is watching the screen.

**Difficulty** decides escalation. ``heavy`` work (a big prompt, or a task that is heavy by nature such as video
analysis) is escalated to the paid tier when the key that would lead is on the free or local tier. ``light`` and
``standard`` work stay on the key the admin chose; difficulty then only orders the rest of the chain. Difficulty
comes from the task and the size of the prompt, and the caller can override it.
"""
from __future__ import annotations
from dataclasses import dataclass, field

LIGHT, STANDARD, HEAVY = "light", "standard", "heavy"


@dataclass(frozen=True)
class Lane:
    code: str
    label: str
    tasks: tuple[str, ...]
    race: bool                    # may two keys run this lane in parallel?
    heavy_by_default: bool = False
    student_waits: bool = False    # someone is looking at the screen
    user_content: bool = True      # the prompt carries the student's own lecture text or question


LANES: dict[str, Lane] = {
    "answer": Lane("answer", "أسئلة وشرح الطالب", ("qa", "explain"), race=True, student_waits=True),
    "content": Lane("content", "تلخيص وخريطة محتوى", ("summary", "concept_map"), race=False),
    "drill": Lane("drill", "اختبارات وبطاقات", ("quiz", "flashcards"), race=False),
    "video": Lane("video", "تحليل فيديو", ("video",), race=False, heavy_by_default=True),
    "admin": Lane("admin", "مهام الإدارة", ("admin",), race=False, user_content=False),
}

TASK_LANE: dict[str, str] = {task: lane.code for lane in LANES.values() for task in lane.tasks}

# How long one provider call may take before the router gives up on that key and moves to the next one. One flat 120 s
# for every task meant a hung key could hold a student's question for two minutes: the answer lane has a person waiting,
# and video analysis is the only lane that really needs minutes. The numbers are generous against measured latency
# (a good answer call took 2-8 s), so a healthy key never trips them.
TIMEOUTS: dict[str, float] = {"answer": 30.0, "content": 120.0, "drill": 60.0, "video": 240.0, "admin": 60.0}


def carries_user_content(task: str | None) -> bool:
    """Does work in this task send real student material (a lecture, a question, an uploaded file) to a model?

    Everything except the platform's own admin work does. This is the test the free-tier rule uses, so a new task added
    to a student lane is covered without touching the rule."""
    return lane(task).user_content


def timeout_seconds(task: str | None) -> float:
    return TIMEOUTS.get(lane_of(task), 120.0)

# Anything a caller passes that is not a known task is treated as a student answer: the safest lane to be
# slow-and-expensive on is the one that also has the most fallbacks, and it never silently drops the race.
DEFAULT_LANE = "answer"


def lane_of(task: str | None) -> str:
    return TASK_LANE.get((task or "").strip(), DEFAULT_LANE)


def lane(task: str | None) -> Lane:
    return LANES[lane_of(task)]


def difficulty_of(task: str | None, prompt: str, light_chars: int = 2500, heavy_chars: int = 12000,
                  override: str | None = None) -> str:
    """How heavy one request is. The caller's override wins (a task may know better than the prompt length does)."""
    if override in (LIGHT, STANDARD, HEAVY):
        return override
    if lane(task).heavy_by_default:
        return HEAVY
    size = len(prompt or "")
    if heavy_chars > 0 and size >= heavy_chars:
        return HEAVY
    if light_chars > 0 and size <= light_chars:
        return LIGHT
    return STANDARD


def tier_preference(difficulty: str) -> int:
    """1 = free/local fits this work, 2 = paid is worth it here, 0 = no preference. Only 2 escalates a request."""
    return {LIGHT: 1, HEAVY: 2}.get(difficulty, 0)


def lane_summary() -> list[dict]:
    """For the admin screen: the lanes as the router sees them."""
    return [{"code": ln.code, "label": ln.label, "tasks": list(ln.tasks), "race": ln.race,
             "heavy_by_default": ln.heavy_by_default, "student_waits": ln.student_waits,
             "timeout_s": TIMEOUTS.get(ln.code), "user_content": ln.user_content} for ln in LANES.values()]
