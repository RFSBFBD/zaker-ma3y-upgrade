from __future__ import annotations
from app.orchestration.study import segment_transcript, segment_time
from conftest import make_user
from test_library import login
from test_quiz import ready_lecture


def test_segment_time_reads_only_real_timestamps():
    assert segment_time("0:45 مرحبا") == 45
    assert segment_time("[1:02:03] text") == 3723
    assert segment_time("no time here 5:30") is None


def test_lecture_detail_segments_match_the_numbers_the_model_cites(db):
    u = make_user(db, phone="01277770066"); lec = ready_lecture(db, u)
    lec.transcript = "0:00 مقدمة عن الزورب.\n\n" + "الزورب وحدة. " * 80 + "\n\n1:30 فقرة تانية عن الكوارك.\n\nفقرة تالتة بدون وقت."
    db.commit()
    c, h = login("01277770066")
    d = c.get(f"/api/lectures/{lec.id}", headers=h).json()
    expect = segment_transcript(lec.transcript)
    assert [s["n"] for s in d["segments"]] == [s.n for s in expect]
    assert [s["text"] for s in d["segments"]] == [s.text for s in expect]
    times = [s["t"] for s in d["segments"]]
    assert 0 in times and 90 in times and None in times
    # the old paragraph split would give a different text for some number: the detail must use the model's own segmentation
    assert "فقرة تالتة" in d["segments"][-1]["text"]


def test_arabic_indic_digits_match_ascii_and_keywords_are_local_and_stable():
    from app.orchestration.study import tokenize, keywords
    assert tokenize("٩١ ألف خلية") == tokenize("91 ألف خلية")
    t = open("/tmp/eval/lecture_big.txt").read() if __import__("os").path.exists("/tmp/eval/lecture_big.txt") else "الزورب نظام. الزورب وحدة. الكراتو وحدة. الكراتو يفرز الفلورا. الفلورا انزيم."
    k = keywords(t)
    assert k and k == keywords(t) and len(set(k)) == len(k) and all(len(w) >= 3 and not w.isdigit() for w in k)
