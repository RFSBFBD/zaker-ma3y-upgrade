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
