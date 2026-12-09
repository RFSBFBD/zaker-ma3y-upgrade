"""The model's answer contract and how a sourced answer is rendered for the student."""
import json

from app.knowledge.answer import parse_sourced, render
from app.knowledge.grounding import Checked, Ref

L = Ref(label="L2", kind="lecture", text="الصمام المترالي بين الأذين الأيسر والبطين الأيسر", title="محاضرة القلب", n=2, lecture_id=7)
K = Ref(label="K1", kind="source", text="الصمام المترالي قاعدته بين الأذين الأيسر والبطين الأيسر", title="كتاب التشريح", n=4, page="12", source_id=3, licence="cc-by-4.0",
        attribution="كتاب التشريح، CC BY 4.0. https://example.org/book")


def test_a_valid_answer_keeps_its_sentences_and_references():
    raw = json.dumps({"sentences": [{"text": "الصمام المترالي بين الأذين والبطين", "refs": ["L2", "K1"]}], "abstain": False}, ensure_ascii=False)
    got = parse_sourced(raw, {"L2", "K1"})
    assert got and not got.abstain and got.sentences[0].refs == ["L2", "K1"]


def test_an_unknown_reference_is_dropped_and_an_empty_sentence_disappears():
    raw = json.dumps({"sentences": [{"text": "جملة بمرجع مش موجود", "refs": ["K9"]}], "abstain": False}, ensure_ascii=False)
    assert parse_sourced(raw, {"K1"}) is None


def test_abstain_true_means_no_answer_at_all():
    got = parse_sourced(json.dumps({"sentences": [], "abstain": True}), {"K1"})
    assert got and got.abstain and got.sentences == []


def test_garbage_and_wrong_shapes_are_refused_not_repaired():
    assert parse_sourced("مش JSON خالص", {"K1"}) is None
    assert parse_sourced(json.dumps({"sentences": "x"}), {"K1"}) is None
    assert parse_sourced(json.dumps({"sentences": [{"text": "", "refs": ["K1"]}]}), {"K1"}) is None


def test_rendering_numbers_each_reference_once_and_shows_the_credit_line():
    content, sources, numbered = render([Checked(text="جملة أولى", refs=[L, K], support=0.9),
                                         Checked(text="جملة تانية", refs=[K], support=0.8)])
    assert [s["number"] for s in sources] == [1, 2]
    assert numbered[0]["refs"] == [1, 2] and numbered[1]["refs"] == [2]
    assert "جملة أولى [1][2]" in content and "جملة تانية [2]" in content
    assert "من محتواك: محاضرة القلب — مقطع 2" in content
    assert "كتاب التشريح، ص 12" in content and "CC BY 4.0" in content and "https://example.org/book" in content
