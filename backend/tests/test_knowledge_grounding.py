"""Per-sentence attribution: the rule that a medical answer may not carry an unsupported sentence."""
from app.knowledge.grounding import NO_SUPPORT_TEXT, Ref, split_sentences, support_ratio, verify_sentences

MITRAL = Ref(label="L1", kind="lecture", title="محاضرة", n=1,
             text="الصمام المترالي بين الأذين الأيسر والبطين الأيسر، وبيمنع رجوع الدم من البطين الأيسر للأذين الأيسر أثناء الانقباض")
BOOK = Ref(label="K1", kind="source", title="مرجع", n=4, page="12", licence="cc-by-4.0", attribution="كتاب، CC BY 4.0",
           text="الصمام المترالي قاعدته بين الأذين الأيسر والبطين الأيسر، وبيمنع رجوع الدم من البطين الأيسر للأذين أثناء انقباض البطين")
REFS = {"L1": MITRAL, "K1": BOOK}


def test_sentences_split_on_punctuation_lines_and_bullets():
    got = split_sentences("جملة أولى كاملة. جملة تانية كاملة\n- نقطة تالتة كاملة")
    assert len(got) == 3 and got[2].startswith("نقطة")


def test_a_short_fragment_joins_the_sentence_before_it():
    got = split_sentences("الصمام المترالي بيمنع الرجوع. و")
    assert len(got) == 1


def test_support_is_high_for_copied_text_and_zero_for_unrelated_text():
    assert support_ratio("الصمام المترالي بين الأذين الأيسر والبطين الأيسر", [MITRAL]) > 0.8
    assert support_ratio("الدواء ده بيتباع في الصيدلية من غير وصفة", [MITRAL]) == 0.0


def test_supported_sentences_are_kept_and_each_one_carries_its_own_reference():
    verdict = verify_sentences([
        {"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["L1"]},
        {"text": "وبيمنع رجوع الدم من البطين الأيسر للأذين الأيسر", "refs": ["K1"]},
    ], REFS)
    assert verdict.ok and len(verdict.sentences) == 2
    assert [r.label for r in verdict.sentences[0].refs] == ["L1"]
    assert [r.label for r in verdict.sentences[1].refs] == ["K1"]


def test_one_invented_figure_condemns_the_whole_answer_even_if_the_rest_is_grounded():
    """A figure with no source means the model is not copying from its references, so no part of that answer is shown."""
    verdict = verify_sentences([
        {"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["L1"]},
        {"text": "الصمام المترالي بيتصلح في 95% من الحالات", "refs": ["L1"]},
    ], REFS)
    assert not verdict.ok and verdict.reason == "unanchored_claim"
    assert verdict.dropped[0]["reason"] == "unanchored"


def test_a_sentence_with_no_reference_is_never_shown():
    verdict = verify_sentences([{"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": []}], REFS)
    assert not verdict.ok and verdict.reason == "not_in_content"
    assert verdict.dropped[0]["reason"] == "no_ref"


def test_a_reference_that_was_never_offered_is_not_accepted():
    verdict = verify_sentences([{"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["K99"]}], REFS)
    assert not verdict.ok and verdict.dropped[0]["reason"] == "no_ref"


def test_half_supported_answer_abstains_instead_of_half_answering():
    verdict = verify_sentences([
        {"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["L1"]},
        {"text": "الدواء ده بيتباع في الصيدلية من غير وصفة طبية", "refs": ["L1"]},
        {"text": "الفحص ده بيتعمل كل ست شهور في العيادة الخارجية", "refs": ["L1"]},
    ], REFS)
    assert not verdict.ok and verdict.reason == "mostly_unsupported" and len(verdict.sentences) == 1


def test_a_framing_line_is_ignored_not_counted_against_the_answer():
    verdict = verify_sentences([
        {"text": "خلينا نشوف:", "refs": ["L1"]},
        {"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["L1"]},
    ], REFS)
    assert verdict.ok and len(verdict.sentences) == 1


def test_no_support_message_names_the_student_content_in_plain_words():
    assert NO_SUPPORT_TEXT.startswith("مش موجود في المحتوى بتاعك")
