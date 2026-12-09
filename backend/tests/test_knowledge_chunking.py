"""Splitting an approved source into citable chunks."""
from app.knowledge.chunking import MAX_CHUNK_CHARS, chunk_text

DOC = """# الجهاز الدوري
## الصمام المترالي
[ص 12]
الصمام المترالي قاعدته بين الأذين الأيسر والبطين الأيسر، وبيمنع رجوع الدم أثناء الانقباض.

وبيساعد في الحفاظ على اتجاه واحد للدم جوه القلب.

## الصمام الأورطي
[ص 15]
الصمام الأورطي بين البطين الأيسر والشريان الأورطي.
"""


def test_headings_and_pages_are_kept_with_every_chunk():
    chunks = chunk_text(DOC)
    assert [c["n"] for c in chunks] == [1, 2, 3]
    assert chunks[0]["heading"] == "الصمام المترالي" and chunks[0]["page"] == "12"
    assert chunks[1]["heading"] == "الصمام المترالي" and chunks[1]["page"] == "12"
    assert chunks[2]["heading"] == "الصمام الأورطي" and chunks[2]["page"] == "15"


def test_page_markers_are_not_left_in_the_text():
    assert all("[ص" not in c["text"] for c in chunk_text(DOC))


def test_a_long_paragraph_is_cut_at_sentence_ends_and_stays_small():
    paragraph = " ".join(f"الجملة رقم {i} بتتكلم عن وظيفة الصمام في الدورة الدموية." for i in range(40))
    chunks = chunk_text(f"# فصل\n{paragraph}")
    assert len(chunks) > 1
    assert all(len(c["text"]) <= MAX_CHUNK_CHARS for c in chunks)
    assert all(c["text"].rstrip().endswith(".") for c in chunks)


def test_english_page_markers_are_accepted():
    chunks = chunk_text("# Chapter\n[[page:42]]\nThe mitral valve sits between the left atrium and the left ventricle.")
    assert chunks[0]["page"] == "42"
