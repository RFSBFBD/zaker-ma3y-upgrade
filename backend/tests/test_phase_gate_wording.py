import json
from sqlalchemy import select
from app.faculties.registry import BASE_POLICY
from app.models import Flashcard
from app.orchestration.agent import run_goal
from app.orchestration.study import tokenize, support_ratio, Segment
from test_agent import mk_lecture
from conftest import FakeProvider, make_user


def test_tokenizer_drops_question_words_and_joined_prefixes():
    assert tokenize("ما هي وظيفة الكلية؟") == ["وظيفه", "كليه"] or "ما" not in tokenize("ما هي وظيفة الكلية؟")
    assert "ترشيح" in tokenize("والترشيح") and "ترشيح" in tokenize("بالترشيح") and "في" not in tokenize("في الكلية")


def test_paraphrase_with_question_words_is_not_refused_for_them():
    seg = Segment(1, "يحدث الترشيح في الكبيبة وهي كتلة من الشعيرات الدموية")
    assert support_ratio("ما هو مكان حدوث الترشيح؟ في الكبيبة", [seg]) >= 0.5
    assert support_ratio("ما هي عاصمة اليابان؟ طوكيو", [seg]) < 0.2   # unrelated claims still fail


def test_policy_does_not_ask_the_model_to_introduce_itself_or_name_the_faculty():
    assert "أنا ذكاء اصطناعي" in BASE_POLICY            # only inside the instruction NOT to write it
    assert "متبدأش" in BASE_POLICY and "متذكرش كلية الطالب" in BASE_POLICY


def test_grouping_node_without_own_words_retrieves_through_its_children(db):
    u = make_user(db)
    lec = mk_lecture(db, u, "يحدث الترشيح في الكبيبة.\n\nيعاد امتصاص الجلوكوز في الأنبوب القريب.")
    lec.pack = {"summary": [], "explanation": [], "brainstorm": [], "dropped": 0,
                "map": {"root": "الكلى", "nodes": [{"id": "g", "label": "وظائف عامة", "parent": "root"}, {"id": "a", "label": "الترشيح", "parent": "g"}]}}
    lec.status = "ready"; db.commit()
    cards = {"cards": [{"front": "أين يحدث الترشيح؟", "back": "في الكبيبة", "cite": 1}]}
    run = run_goal(db, FakeProvider(json.dumps(cards, ensure_ascii=False)), u, "flashcards", "g1", lec.id, {"concept": "وظائف عامة"})
    assert run.status == "done" and len(db.scalars(select(Flashcard)).all()) == 1


def test_timed_lines_each_start_their_own_segment_so_video_links_hit_the_right_minute():
    from app.lectures.video import segment_links
    from app.orchestration.study import segment_transcript
    tx = ("0:00 مقدمة قصيرة عن الكلية.\n\n1:05 يحدث الترشيح في الكبيبة.\n\n2:10 معدل الترشيح الكبيبي الطبيعي حوالي 125 مل في الدقيقة.\n\n"
          "3:20 يعاد امتصاص الجلوكوز في الأنبوب القريب.")
    segs = segment_transcript(tx)
    assert len(segs) == 4 and segs[2].text.startswith("2:10")
    links = segment_links(tx, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert links[3].endswith("&t=130s") and links[2].endswith("&t=65s")
    assert len(segment_transcript("جملة أولى. جملة ثانية.\n\nفقرة تانية بدون وقت.")) == 1   # untimed text still merges as before
