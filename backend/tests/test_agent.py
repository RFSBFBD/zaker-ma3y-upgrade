import json
import pytest
from sqlalchemy import select
from app.core.settings_store import set_setting
from app.models import AgentRun, AgentStep, ChatMessage, LedgerEntry, Lecture, Subject
from app.orchestration import agent
from app.orchestration.agent import ABSTAIN_TEXT, run_goal
from conftest import FakeProvider, GOOD_PACK, LECTURE, make_user


def mk_lecture(db, user, transcript=LECTURE):
    s = Subject(user_id=user.id, name="مادة")
    db.add(s)
    db.flush()
    lec = Lecture(user_id=user.id, subject_id=s.id, title="t", source="text", status="processing", transcript=transcript)
    db.add(lec)
    db.commit()
    return lec


def steps(db, run):
    return [(s.tool, s.status) for s in db.scalars(select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.idx))]


def test_study_pack_happy_path_records_trace_and_ledger(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider(GOOD_PACK)
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "done" and p.calls == 1 and run.llm_calls == 1
    db.refresh(lec)
    assert lec.status == "ready" and lec.pack["summary"][0]["cites"] == [1] and lec.pack_bytes > 0
    names = [t for t, _ in steps(db, run)]
    assert names == agent.PLANS["study_pack"]
    assert dict(steps(db, run))["repair_pack"] == "skipped"
    led = db.scalars(select(LedgerEntry).where(LedgerEntry.user_id == u.id)).all()
    assert len(led) == 1 and led[0].status == "done" and led[0].run_id == run.id and led[0].cost_usd > 0


def test_same_idempotency_key_returns_stored_result_without_new_call(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider(GOOD_PACK)
    r1 = run_goal(db, p, u, "study_pack", "k1", lec.id)
    r2 = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert r1.id == r2.id and p.calls == 1


def test_no_key_means_ai_not_connected_and_nothing_fabricated(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    run = run_goal(db, None, u, "study_pack", "k1", lec.id)
    db.refresh(lec)
    assert run.status == "failed" and run.error == "ai_not_connected"
    assert lec.status == "needs_ai" and lec.pack is None
    assert db.scalars(select(LedgerEntry)).all() == []


def test_identical_lecture_is_served_from_cache_without_a_model_call(db):
    u = make_user(db)
    a, b = mk_lecture(db, u), mk_lecture(db, u)
    p = FakeProvider(GOOD_PACK)
    run_goal(db, p, u, "study_pack", "ka", a.id)
    run = run_goal(db, p, u, "study_pack", "kb", b.id)
    db.refresh(b)
    assert p.calls == 1 and run.status == "done" and b.status == "ready"
    assert any(e.cache_hit for e in db.scalars(select(LedgerEntry)))
    # a cached result is available even with no provider configured
    c = mk_lecture(db, u)
    assert run_goal(db, None, u, "study_pack", "kc", c.id).status == "done"


def test_cache_is_not_shared_between_students(db):
    u1, u2 = make_user(db), make_user(db, phone="01099999999")
    p = FakeProvider(GOOD_PACK)
    run_goal(db, p, u1, "study_pack", "k1", mk_lecture(db, u1).id)
    run_goal(db, p, u2, "study_pack", "k2", mk_lecture(db, u2).id)
    assert p.calls == 2


def test_approval_gate_pauses_then_resumes_after_admin_approval(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    set_setting(db, "approval_cost_threshold_usd", "0")
    db.commit()
    p = FakeProvider(GOOD_PACK)
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "awaiting_approval" and p.calls == 0
    db.refresh(lec)
    assert lec.status == "awaiting_approval"
    run.state = {**run.state, "approved": True}
    db.commit()
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "done" and p.calls == 1
    done = [t for t, s in steps(db, run) if s in ("ok", "skipped")]
    assert "load_lecture" in done  # completed steps were checkpointed and not redone


def test_invalid_model_output_gets_exactly_one_repair_call(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider(["هذا ليس JSON", GOOD_PACK])
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "done" and p.calls == 2 and run.llm_calls == 2
    assert dict(steps(db, run))["repair_pack"] == "ok"


def test_model_call_limit_is_enforced(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    set_setting(db, "max_llm_calls_per_run", "1")
    db.commit()
    p = FakeProvider(["هذا ليس JSON", GOOD_PACK])
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "failed" and run.error == "llm_call_limit" and p.calls == 1


def test_repair_that_is_still_invalid_fails_and_does_not_loop(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider(["bad", "still bad", "never reached"])
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "failed" and run.error == "bad_model_output" and p.calls == 2
    db.refresh(lec)
    assert lec.pack is None and lec.status == "failed"


def test_transient_provider_error_retries_once_and_charges_once(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider(GOOD_PACK, fail_times=1)
    run = run_goal(db, p, u, "study_pack", "k1", lec.id, sleep=lambda s: None)
    assert run.status == "done" and p.calls == 2
    assert len(db.scalars(select(LedgerEntry).where(LedgerEntry.status == "done")).all()) == 1


def test_persistent_provider_error_releases_the_reservation(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider(GOOD_PACK, fail_times=5)
    run = run_goal(db, p, u, "study_pack", "k1", lec.id, sleep=lambda s: None)
    assert run.status == "failed" and run.error == "provider_error" and p.calls == 2
    assert [e.status for e in db.scalars(select(LedgerEntry))] == ["released"]


def test_citations_to_missing_segments_are_dropped(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    bad = json.loads(json.dumps(GOOD_PACK))
    bad["summary"].append({"text": "نقطة بمصدر مخترع", "cites": [99]})
    bad["summary"].append({"text": "نقطة من غير مصدر", "cites": []})
    run = run_goal(db, FakeProvider(bad), u, "study_pack", "k1", lec.id)
    db.refresh(lec)
    assert run.status == "done" and len(lec.pack["summary"]) == 1 and lec.pack["dropped"] == 2


def test_map_nodes_with_bad_parents_or_depth_are_dropped(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = json.loads(json.dumps(GOOD_PACK))
    p["map"]["nodes"] += [{"id": "x", "label": "يتيم", "parent": "nope"}, {"id": "c", "label": "c", "parent": "b"},
                          {"id": "d", "label": "d", "parent": "c"}, {"id": "a", "label": "مكرر", "parent": "root"}]
    run_goal(db, FakeProvider(p), u, "study_pack", "k1", lec.id)
    db.refresh(lec)
    ids = [n["id"] for n in lec.pack["map"]["nodes"]]
    assert ids == ["a", "b", "c"]  # depth 4 ('d'), orphan and duplicate id removed


def test_other_students_lecture_is_not_readable(db):
    owner, other = make_user(db), make_user(db, phone="01099999999")
    lec = mk_lecture(db, owner)
    run = run_goal(db, FakeProvider(GOOD_PACK), other, "study_pack", "k1", lec.id)
    assert run.status == "failed" and run.error == "lecture_not_found"
    q = run_goal(db, FakeProvider({}), other, "answer", "k2", lec.id, {"question": "الزورب"})
    assert q.status == "failed" and q.error == "lecture_not_found"


# ---------------- answers ----------------
def ask(db, u, lec, p, q, key):
    return run_goal(db, p, u, "answer", key, lec.id, {"question": q})


def test_answer_is_grounded_and_cited(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider({"answer": "الكتلة الخيالية بتتقاس بوحدة اسمها زورب", "cites": [1], "supported": True})
    run = ask(db, u, lec, p, "الكتلة الخيالية بتتقاس بإيه؟", "q1")
    assert run.status == "done"
    msgs = db.scalars(select(ChatMessage).order_by(ChatMessage.id)).all()
    assert [m.role for m in msgs] == ["user", "assistant"] and msgs[1].cites == [1]


def test_unrelated_question_abstains_without_spending_anything(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider({"answer": "x", "cites": [1], "supported": True})
    run = ask(db, u, lec, p, "ما هي عاصمة اليابان؟", "q1")
    assert run.status == "abstained" and p.calls == 0
    assert db.scalars(select(LedgerEntry)).all() == []
    assert db.scalars(select(ChatMessage).where(ChatMessage.abstained)).one().content == ABSTAIN_TEXT


def test_model_saying_unsupported_abstains_and_refunds_trial_question(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider({"answer": "لا أعرف", "cites": [], "supported": False})
    run = ask(db, u, lec, p, "الزورب بيتحسب إزاي؟", "q1")
    assert run.status == "abstained"
    assert all(e.status == "released" for e in db.scalars(select(LedgerEntry)))


def test_answer_citing_a_segment_that_was_not_retrieved_is_rejected(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider({"answer": "الزورب بيتحسب من اللمعان", "cites": [3], "supported": True})
    run = ask(db, u, lec, p, "الزورب بيتحسب إزاي؟", "q1")
    assert run.status == "abstained"


def test_answer_with_no_support_in_cited_text_abstains(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    p = FakeProvider({"answer": "ترامب فاز بالانتخابات الأمريكية", "cites": [1], "supported": True})
    assert ask(db, u, lec, p, "الزورب بيتحسب إزاي؟", "q1").status == "abstained"


def test_trial_question_cap_blocks_further_questions(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    set_setting(db, "trial_chat_questions", "2")
    db.commit()
    p = FakeProvider({"answer": "الكتلة الخيالية بتتقاس بوحدة اسمها زورب", "cites": [1], "supported": True})
    results = [ask(db, u, lec, p, "الكتلة الخيالية بتتقاس بإيه؟", f"q{i}") for i in range(3)]
    assert [r.status for r in results] == ["done", "done", "failed"] and results[2].error == "question_cap"


def test_kill_switch_stops_all_model_calls(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    set_setting(db, "ai_enabled", "0")
    db.commit()
    p = FakeProvider(GOOD_PACK)
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.error == "ai_disabled" and p.calls == 0


def test_disabled_image_tool_is_refused_and_listed(db, monkeypatch):
    assert agent.REGISTRY["generate_image"].kind == "disabled"
    monkeypatch.setitem(agent.PLANS, "illustrate", ["generate_image"])
    u = make_user(db)
    run = run_goal(db, FakeProvider({}), u, "illustrate", "k1", None)
    assert run.status == "failed" and run.error == "tool_disabled"


def test_step_limit_stops_the_run(db):
    u = make_user(db)
    lec = mk_lecture(db, u)
    set_setting(db, "max_steps_per_run", "3")
    db.commit()
    run = run_goal(db, FakeProvider(GOOD_PACK), u, "study_pack", "k1", lec.id)
    assert run.status == "failed" and run.error == "step_limit"
