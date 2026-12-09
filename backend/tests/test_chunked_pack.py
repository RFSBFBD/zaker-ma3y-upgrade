import json
from sqlalchemy import select
from app.core.settings_store import set_setting
from app.models import LedgerEntry
from app.orchestration.agent import run_goal
from app.orchestration.study import segment_transcript, split_windows, local_segments, merge_packs, remap_pack, parse_pack
from conftest import FakeProvider, make_user
from test_agent import mk_lecture


def lecture_text(n):
    return "\n\n".join(f"الفقرة رقم {i} تتكلم عن عضو خيالي اسمه Organ{i} وهرمونه Hormone{i} " + ("وصف إضافي طويل عن العضو، " * 14) for i in range(1, n + 1))


def reply_for(i):
    return {"summary": [{"text": f"الفقرة رقم {i} تتكلم عن عضو خيالي اسمه Organ{i} وهرمونه Hormone{i}", "cites": [1], "important": i == 2}],
            "explanation": [{"title": f"Organ{i}", "text": f"عضو خيالي اسمه Organ{i} وهرمونه Hormone{i}", "cites": [1]}],
            "map": {"root": "الأعضاء", "nodes": [{"id": "a", "label": f"Organ{i}", "parent": "root"}]},
            "brainstorm": ["سؤال مشترك؟", f"سؤال {i}؟"]}


def test_windows_cover_every_segment_once_in_order():
    segs = segment_transcript(lecture_text(60))
    w = split_windows(segs)
    assert [len(x) for x in w] == [24, 24, 12] and [s.n for x in w for s in x] == [s.n for s in segs]


def test_long_lecture_is_split_merged_and_cites_point_at_real_segments(db):
    u = make_user(db)
    lec = mk_lecture(db, u, lecture_text(60))
    segs = segment_transcript(lec.transcript)
    # part k's local segment 1 is the lecture's segment 24*(k-1)+1, which is paragraph 24*(k-1)+1
    p = FakeProvider([reply_for(1), reply_for(25), reply_for(49)])
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "done" and p.calls == 3 and run.llm_calls == 3
    db.refresh(lec)
    cites = [c for it in lec.pack["summary"] for c in it["cites"]]
    assert cites == [1, 25, 49]
    assert all(1 <= c <= len(segs) for c in cites)
    assert all(not it["weak"] for it in lec.pack["summary"])
    assert lec.pack["brainstorm"].count("سؤال مشترك؟") == 1          # duplicate dropped
    ids = [n["id"] for n in lec.pack["map"]["nodes"]]
    assert len(ids) == len(set(ids)) == 3
    assert "الفقرة رقم 25" in p.prompts[1] and "الفقرة رقم 1 " not in p.prompts[1].split("<lecture_segments id=")[1]  # each call sees only its own window
    assert len(db.scalars(select(LedgerEntry)).all()) == 3


def test_one_bad_part_fails_the_whole_pack_and_nothing_partial_is_saved(db):
    u = make_user(db)
    lec = mk_lecture(db, u, lecture_text(60))
    p = FakeProvider([reply_for(1), "not json", reply_for(49)])
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "failed" and run.error == "bad_model_output" and p.calls == 2
    db.refresh(lec)
    assert lec.pack is None and lec.status == "failed"


def test_truncated_part_stops_at_once_with_no_further_calls(db):
    u = make_user(db)
    lec = mk_lecture(db, u, lecture_text(60))
    p = FakeProvider([reply_for(1)], fail_times=0)
    orig = p.generate
    def gen(system, prompt, json_mode=False):
        if p.calls == 1:
            p.calls += 1
            from app.orchestration.provider import ProviderError
            raise ProviderError("truncated")
        return orig(system, prompt, json_mode)
    p.generate = gen
    # first call succeeds, second raises a non-retried provider error
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "failed" and run.error == "provider_error" and p.calls == 2


def test_more_windows_than_the_call_cap_are_studied_in_slices(db):
    """The cap is respected, not bypassed: the first run covers three windows and leaves the rest queued."""
    u = make_user(db)
    lec = mk_lecture(db, u, lecture_text(100))   # 5 windows, cap is 3
    p = FakeProvider([reply_for(i) for i in (1, 25, 49)])
    run = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert run.status == "done" and run.llm_calls == 3 and p.calls == 3
    db.refresh(lec)
    assert lec.status == "processing" and lec.pack["win_to"] == 3
    lec2 = mk_lecture(db, u, lecture_text(100))
    set_setting(db, "max_llm_calls_per_run", "5"); db.commit()
    p2 = FakeProvider([reply_for(i) for i in (1, 25, 49, 73, 97)])
    run2 = run_goal(db, p2, u, "study_pack", "k2", lec2.id)
    assert run2.status == "done" and p2.calls == 5
    db.refresh(lec2)
    assert lec2.status == "ready"


def test_retry_inside_a_part_counts_one_logical_call(db):
    u = make_user(db)
    lec = mk_lecture(db, u, lecture_text(30))    # 2 windows
    p = FakeProvider([reply_for(1), reply_for(25)], fail_times=1)
    run = run_goal(db, p, u, "study_pack", "k1", lec.id, sleep=lambda s: None)
    assert run.status == "done" and run.llm_calls == 2 and p.calls == 3   # 3 requests: the retry is visible to the HTTP ceiling


def test_merge_adds_citations_of_a_dropped_duplicate_to_the_kept_one():
    segs = local_segments(segment_transcript(lecture_text(30))[:2])
    a = parse_pack(json.dumps(reply_for(1), ensure_ascii=False), segs)
    b = parse_pack(json.dumps({**reply_for(1), "summary": [{"text": reply_for(1)["summary"][0]["text"] + "!", "cites": [2]}]}, ensure_ascii=False), segs)
    m = merge_packs([a, b])
    assert len(m.summary) == 1 and m.summary[0].cites == [1, 2]


def test_long_lecture_finishes_across_several_runs_without_raising_the_cap(db):
    """A lecture bigger than the per-run call cap is studied in slices: each run stays inside the cap, carries its
    finished slice forward, and the last slice marks the lecture ready. The cap is never raised."""
    from app.jobs import queue, worker

    u = make_user(db)
    lec = mk_lecture(db, u, lecture_text(60))          # three windows
    set_setting(db, "max_llm_calls_per_run", "1")
    db.commit()
    p = FakeProvider([reply_for(1), reply_for(25), reply_for(49)])

    first = run_goal(db, p, u, "study_pack", "k1", lec.id)
    assert first.status == "done" and first.llm_calls == 1 and p.calls == 1
    db.refresh(lec)
    assert lec.status == "processing" and lec.pack["win_to"] == 1
    assert len(lec.pack["partial_parts"]) == 1

    for _ in range(5):                                  # the next slices arrive as their own queued jobs
        if not worker.run_once(db, p):
            break
    db.refresh(lec)
    assert lec.status == "ready" and p.calls == 3
    assert [c for it in lec.pack["summary"] for c in it["cites"]] == [1, 25, 49]
    assert queue.claim(db) is None                      # nothing left waiting
