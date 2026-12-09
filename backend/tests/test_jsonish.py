"""The two malformed model replies captured from real OpenRouter calls (2026-12-08, gpt-oss-120b), and the guard rails
that must survive the repair: a correct answer inside a broken wrapper is read, and nothing else gets easier."""
from app.core import jsonish
from app.learning.xcheck import parse_judge
from app.orchestration.study import Segment, parse_answer

SEGS = [Segment(1, "Warfarin reduces clotting factors II, VII, IX and X. The usual target INR is 2.5.")]
DOUBLED = '{"final{":{"answer":"The usual target INR is 2.5.","cites":[1],"supported":true}}'
JUDGE_PROSE = '{"analysis}: Need to check if each claim in answer is supported by lecture segments. Answer: "   : 1.2'
GOOD = '{"answer":"The usual target INR is 2.5.","cites":[1],"supported":true}'


def test_the_captured_answer_inside_a_broken_wrapper_is_read():
    ans = parse_answer(DOUBLED, SEGS)
    assert ans is not None and ans.answer == "The usual target INR is 2.5." and ans.cites == [1]


def test_the_captured_prose_judge_reply_is_still_a_no():
    assert parse_judge(JUDGE_PROSE) is False


def test_a_judge_verdict_inside_a_wrapper_is_read_and_still_checked():
    assert parse_judge('{"final":{"supported":true,"contradicted":false}}') is True
    assert parse_judge('{"final":{"supported":true,"contradicted":true}}') is False
    assert parse_judge('{"final":{"supported":"true","contradicted":false}}') is False   # strings are not verdicts


def test_a_fenced_answer_still_parses():
    assert parse_answer("```json\n" + GOOD + "\n```", SEGS) is not None


def test_an_unsupported_answer_is_still_refused():
    assert parse_answer('{"answer":"The usual target INR is 2.5.","cites":[1],"supported":false}', SEGS) is None


def test_an_answer_without_a_real_citation_is_still_refused():
    assert parse_answer('{"answer":"The usual target INR is 2.5.","cites":[9],"supported":true}', SEGS) is None
    assert parse_answer('{"answer":"The usual target INR is 2.5.","supported":true}', SEGS) is None


def test_no_object_is_not_invented():
    assert jsonish.loads("I cannot answer that.") is None
    assert jsonish.find("I cannot answer that.", ("answer",)) is None


def test_braces_inside_strings_do_not_break_the_scan():
    o = jsonish.loads('sure: {"answer":"keep {this} and {that}","cites":[1],"supported":true}')
    assert o is not None and o["answer"] == "keep {this} and {that}"


def test_a_prose_judge_reply_is_retried_once_with_the_shape_and_then_accepted(db, monkeypatch):
    """One real call answered the judge in prose. The retry asks for the object only; a second prose reply still abstains."""
    import json
    from app.orchestration.agent import run_goal
    from conftest import FakeProvider, make_user
    from test_agent import mk_lecture

    EN = "Warfarin inhibits vitamin K epoxide reductase. The usual target INR for most patients is 2.5."
    ANS = {"answer": "هدف الـ INR في معظم المرضى هو 2.5.", "cites": [1], "supported": True}
    u = make_user(db, phone="01280000031")
    lec = mk_lecture(db, u, EN); lec.status = "ready"; db.commit()
    p = FakeProvider([json.dumps(ANS, ensure_ascii=False), JUDGE_PROSE, '{"supported":true,"contradicted":false}'])
    run = run_goal(db, p, u, "answer", "retry-judge-1", lec.id, {"question": "إيه هدف الـ INR؟", "intent": "ask", "lang": None})
    assert run.status == "done", run.error
    assert p.calls == 3 and "JSON" in p.prompts[-1]

    # a second prose reply still abstains: the retry repairs the framing, it does not buy the verdict
    p2 = FakeProvider([json.dumps(ANS, ensure_ascii=False), JUDGE_PROSE, JUDGE_PROSE])
    run2 = run_goal(db, p2, u, "answer", "retry-judge-2", lec.id, {"question": "إيه هدف الـ INR؟", "intent": "ask", "lang": None})
    assert run2.status == "abstained" and run2.error == "cross_language_not_verified" and p2.calls == 3


def test_an_analysis_only_reply_is_retried_once_and_then_answered(db, monkeypatch):
    """A real call put the whole reasoning into {"analysis": ...} and never wrote answer/supported. One retry with the
    shape spelled out recovers it; a supported=false verdict is never retried (that is the model's judgment, not a fault)."""
    import json
    from app.orchestration.agent import run_goal
    from conftest import FakeProvider, make_user
    from test_agent import mk_lecture

    LEC = "الزورب بيتحسب من عدد اللمعان في الثانية. الجهاز الأزرق بيسجل اللمعان كل دقيقة."
    GOOD_ANS = {"answer": "الزورب بيتحسب من عدد اللمعان في الثانية.", "cites": [1], "supported": True}
    u = make_user(db, phone="01280000041")
    lec = mk_lecture(db, u, LEC); lec.status = "ready"; db.commit()
    p = FakeProvider(['{"analysis": "The user asks how zorb is calculated. The segment says it is the glimmers per second."}',
                      json.dumps(GOOD_ANS, ensure_ascii=False)])
    run = run_goal(db, p, u, "answer", "retry-answer-1", lec.id, {"question": "إزاي الزورب بيتحسب؟", "intent": "ask", "lang": None})
    assert run.status == "done", run.error
    assert p.calls == 2 and "ممنوع أي مفاتيح تانية" in p.prompts[-1]

    # a real "not in the lecture" verdict is one call, not two: the retry does not push the model to invent support
    p2 = FakeProvider([json.dumps({"answer": "مش موجودة في المحاضرة", "cites": [1], "supported": False}, ensure_ascii=False)])
    run2 = run_goal(db, p2, u, "answer", "retry-answer-2", lec.id, {"question": "الزورب اتعمل سنة كام؟", "intent": "ask", "lang": None})
    assert run2.status == "abstained" and p2.calls == 1


def test_a_citation_number_the_model_never_got_is_retried_once(db, monkeypatch):
    """A real call answered correctly and cited [2] when only [1] was retrieved; the filter emptied it into an abstain.
    The retry names the allowed numbers, and an invented citation that survives the retry is still refused."""
    import json
    from app.orchestration.agent import run_goal
    from conftest import FakeProvider, make_user
    from test_agent import mk_lecture

    LEC = "الزورب بيتحسب من عدد اللمعان في الثانية."
    u = make_user(db, phone="01280000051")
    lec = mk_lecture(db, u, LEC); lec.status = "ready"; db.commit()
    bad = {"answer": "الزورب بيتحسب من عدد اللمعان في الثانية.", "cites": [2], "supported": True}
    good = {"answer": "الزورب بيتحسب من عدد اللمعان في الثانية.", "cites": [1], "supported": True}
    p = FakeProvider([json.dumps(bad, ensure_ascii=False), json.dumps(good, ensure_ascii=False)])
    run = run_goal(db, p, u, "answer", "retry-cites-1", lec.id, {"question": "إزاي الزورب بيتحسب؟", "intent": "ask", "lang": None})
    assert run.status == "done", run.error
    assert p.calls == 2 and "الأرقام المسموحة" in p.prompts[0] and "الأرقام المسموحة" in p.prompts[-1]

    p2 = FakeProvider([json.dumps(bad, ensure_ascii=False), json.dumps(bad, ensure_ascii=False)])
    run2 = run_goal(db, p2, u, "answer", "retry-cites-2", lec.id, {"question": "إزاي الزورب بيتحسب؟", "intent": "ask", "lang": None})
    assert run2.status == "abstained" and run2.error == "unsupported_or_invalid" and p2.calls == 2
