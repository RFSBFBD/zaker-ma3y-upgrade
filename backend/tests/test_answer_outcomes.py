"""The admin sees the answer pipeline's own numbers, from the rows the pipeline writes.

The owner's target is a success rate. Before this the admin screen only knew about provider calls, so the rate on the
screen and the rate a measurement produced were two different things. Both now read ``answer_outcome`` rows.
"""
from datetime import datetime, timezone

from app.models import AuditLog
from app.orchestration.agent import _note_answer_outcome
from conftest import make_user
from test_library import login


class _Run:
    """The three fields the note reads; a real AgentRun needs a whole plan behind it."""
    def __init__(self, user_id: int, goal: str = "answer", id: int = 1):
        self.user_id, self.goal, self.id = user_id, goal, id


def _rows(db):
    db.expire_all()
    return [(r.detail or {}) for r in db.query(AuditLog).filter(AuditLog.action == "answer_outcome").all()]


def test_an_answered_question_is_recorded_as_ok(db):
    u = make_user(db)
    _note_answer_outcome(db, _Run(u.id), "done", None, retries=1)
    db.commit()
    assert _rows(db)[-1] == {"outcome": "ok", "reason": "", "retries": 1, "goal": "answer", "run_id": 1}


def test_an_abstain_keeps_its_reason(db):
    u = make_user(db)
    _note_answer_outcome(db, _Run(u.id), "abstained", "unanchored_claim")
    db.commit()
    assert _rows(db)[-1]["outcome"] == "abstain" and _rows(db)[-1]["reason"] == "unanchored_claim"


def test_a_credit_failure_is_infrastructure_not_a_quality_miss(db):
    u = make_user(db)
    _note_answer_outcome(db, _Run(u.id), "failed", "insufficient_credit")
    _note_answer_outcome(db, _Run(u.id), "failed", "bad_model_output")
    db.commit()
    assert [r["outcome"] for r in _rows(db)][-2:] == ["infra", "failed"]


def test_a_non_answer_goal_is_not_counted(db):
    u = make_user(db)
    _note_answer_outcome(db, _Run(u.id, goal="summary"), "done", None)
    db.commit()
    assert _rows(db) == []


def test_the_endpoint_computes_both_rates_with_their_unit(db):
    admin = make_user(db, phone="01240000031", role="admin")
    for i, (outcome, reason) in enumerate([("ok", ""), ("ok", ""), ("ok", ""), ("abstain", "unanchored_claim"),
                                           ("abstain", "nothing_retrieved"), ("infra", "insufficient_credit")]):
        db.add(AuditLog(actor_id=admin.id, action="answer_outcome",
                        detail={"outcome": outcome, "reason": reason, "retries": 0, "goal": "answer", "run_id": i},
                        created_at=datetime.now(timezone.utc)))
    db.commit()
    ac, ah = login("01240000031")
    j = ac.get("/api/admin/ai/router/answers", headers=ah).json()
    assert j["runs"] == 6 and j["ok"] == 3 and j["abstain"] == 2 and j["infra"] == 1
    assert j["quality_rate_pct"] == 60.0          # 3 of 5 judged (the credit failure is not a verdict)
    assert j["student_view_rate_pct"] == 50.0     # 3 of 6 runs
    assert j["reasons"]["unanchored_claim"] == 1
