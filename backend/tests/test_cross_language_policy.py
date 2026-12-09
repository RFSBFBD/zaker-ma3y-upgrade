"""The cross-language judge: a contradiction refuses the answer, "could not confirm" lets it through and is counted.

Measured 2026-12-09 on the free path (Cloudflare gpt-oss-120b, 20 mixed questions: an Arabic question on an English
lecture and the reverse): 3 of 20 answers that were correct and cited the right segment came back
``{"supported": false, "contradicted": false}`` and the student was told "not found in this lecture". The one answer that
was actually wrong (it invented "24 hours") was caught by the number gate before the judge ever ran.

So: refuse on ``contradicted: true`` only, keep the number gate always on, and mark every kept-but-unconfirmed answer in
``answer_outcome`` so the admin can measure it (``unconfirmed`` / ``unconfirmed_pct``) and go back to the strict policy
on numbers rather than on a feeling.
"""
from app.models import AuditLog
from app.orchestration.agent import run_goal
from app.orchestration.provider import GenResult
from conftest import make_user
from test_agent import mk_lecture

EN = ("Penicillins inhibit bacterial cell wall synthesis by binding penicillin-binding proteins, which blocks "
      "peptidoglycan cross-linking. Aminoglycosides bind the 30S ribosomal subunit and are ototoxic.")
GOOD = '{"answer": "البنسلينات بتمنع تكوين جدار الخلية عن طريق ربط بروتينات جدار الخلية.", "cites": [1], "supported": true}'


class Fake:
    """Scripted provider: the rewrite call, the answer call and the judge call are told apart by their prompt."""
    name, model = "fake", "m-1"

    def __init__(self, verdict: str, answer: str = GOOD):
        self.verdict, self.answer, self.seen = verdict, answer, []

    def estimate_cost(self, tokens_in, tokens_out, audio=False):
        return 0.0

    def generate(self, system, prompt, json_mode=False, timeout=None):
        self.seen.append(prompt)
        if "بتراجع إجابة" in prompt:
            return GenResult(self.verdict, 10, 5)
        if "كلمات بحث" in prompt:
            return GenResult('{"terms": ["penicillin", "cell wall"]}', 10, 5)
        return GenResult(self.answer, 10, 5)


def _run(db, verdict, phone, key, answer=GOOD):
    u = make_user(db, phone=phone)
    lec = mk_lecture(db, u, EN); lec.status = "ready"; db.commit()
    p = Fake(verdict, answer)
    run = run_goal(db, p, u, "answer", key, lec.id, {"question": "إزاي البنسلينات بتمنع تكوين جدار الخلية؟", "intent": "ask", "lang": None})
    return run, p


def _outcome(db, run_id):
    return db.query(AuditLog).filter(AuditLog.action == "answer_outcome",
                                     AuditLog.detail["run_id"].astext == str(run_id)).first()


def test_a_contradiction_refuses_the_answer(db):
    run, _ = _run(db, '{"supported": false, "contradicted": true}', "01280000091", "judge-c1")
    assert run.status == "abstained" and run.error == "cross_language_contradicted"


def test_could_not_confirm_answers_the_student_and_is_marked(db):
    run, p = _run(db, '{"supported": false, "contradicted": false}', "01280000092", "judge-c2")
    assert run.status == "done", run.error
    assert any("بتراجع إجابة" in s for s in p.seen), "the judge really ran"
    row = _outcome(db, run.id)
    assert row is not None
    assert row.detail["outcome"] == "ok" and row.detail.get("unconfirmed") is True, "kept, and marked apart from a clean ok"


def test_a_confirmed_answer_carries_no_mark(db):
    run, _ = _run(db, '{"supported": true, "contradicted": false}', "01280000093", "judge-c3")
    assert run.status == "done"
    assert not (_outcome(db, run.id).detail or {}).get("unconfirmed")


def test_no_verdict_at_all_still_fails_closed(db):
    run, _ = _run(db, "مش عارف أحكم على الإجابة دي.", "01280000094", "judge-c4")
    assert run.status == "abstained" and run.error == "cross_language_not_verified"


def test_an_invented_number_is_refused_even_when_the_judge_would_let_it_through(db):
    """The number gate runs before the judge and is never softened: it is what caught the one wrong answer in the sample."""
    invented = '{"answer": "البنسلينات بتمنع تكوين جدار الخلية في خلال 24 ساعة.", "cites": [1], "supported": true}'
    run, p = _run(db, '{"supported": false, "contradicted": false}', "01280000095", "judge-c5", answer=invented)
    assert run.status == "abstained" and run.error == "unanchored_claim"
    assert not any("بتراجع إجابة" in s for s in p.seen), "the number gate decided before any judge call"
