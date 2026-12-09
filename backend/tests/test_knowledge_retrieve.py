"""Word ranking over the approved library (pure, no database, no model)."""
from app.knowledge.retrieve import rank

CHUNKS = [
    "الصمام المترالي بين الأذين الأيسر والبطين الأيسر وبيمنع رجوع الدم",
    "الصمام الأورطي بين البطين الأيسر والشريان الأورطي",
    "الدورة الدموية الصغرى بتمشي من القلب للرئة وترجع للقلب",
]


def test_the_chunk_that_holds_the_answer_ranks_first():
    got = rank(CHUNKS, "الصمام المترالي بيمنع رجوع الدم فين؟", 2)
    assert got and got[0][0] == 0


def test_a_rare_term_outweighs_a_word_that_repeats_everywhere():
    texts = ["الصمام المترالي في القلب", "الصمام الأورطي في القلب", "الصمام الرئوي في القلب وبيسموه pulmonic"]
    got = rank(texts, "pulmonic", 1)
    assert got and got[0][0] == 2


def test_an_unrelated_question_matches_nothing():
    assert rank(CHUNKS, "الدواء ده بيتباع فين؟", 3) == []


def test_empty_query_matches_nothing():
    assert rank(CHUNKS, "  ", 3) == []
