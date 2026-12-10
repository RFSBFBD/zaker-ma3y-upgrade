"""The retrieval fallback on a lecture whose answer the words alone cannot find.

Measured 2026-12-09 on a 150-segment English lecture with an Arabic question: the rewrite call answered
`{"terms": []}`, retrieval stayed empty, and the pipeline refused with `nothing_retrieved` although the answer sat in
segment 75. These tests pin the two halves of the fix: an empty or unreadable rewrite is retried once with a simpler
prompt, and a refusal is only allowed once the embedding path has actually run on the lecture.
"""
from __future__ import annotations
import json

from app.core.settings_store import set_setting
from app.orchestration import embed
from app.orchestration.agent import run_goal
from conftest import FakeProvider, make_user
from test_agent import mk_lecture

# English lecture, Arabic question: cross-language (so the rewrite path applies) and no shared words, so the word
# ranking finds nothing and the answer lives in one segment only.
LEC = ("In renal impairment, the maximum daily dose of metformin is 1000 mg.\n\n"
       "Penicillins block the transpeptidation step of peptidoglycan cross-linking.\n\n"
       "Rifampicin inhibits DNA-dependent RNA polymerase.")
Q = "إيه أقصى جرعة يومية من الميتفورمين في حالة ضعف الكلى؟"
ANS = json.dumps({"answer": "أقصى جرعة يومية 1000 مجم في ضعف الكلى.", "cites": [1], "supported": True}, ensure_ascii=False)
JUDGE = json.dumps({"supported": True, "contradicted": False})


def _run(db, replies, key, llm_cap="6"):
    """A cross-language run needs rewrite + answer + judge, and these tests add the retry: give the cap room for it."""
    set_setting(db, "max_llm_calls_per_run", llm_cap)
    db.commit()
    u = make_user(db, phone=f"0101240{abs(hash(key)) % 10000:04d}")
    lec = mk_lecture(db, u, LEC)
    p = FakeProvider(replies)
    r = run_goal(db, p, u, "answer", key, lec.id, {"question": Q, "intent": "explain", "lang": "egy"})
    return r, p


def test_an_empty_rewrite_is_retried_with_a_simpler_prompt(db):
    """The model sometimes answers {"terms": []}. One retry with plain words must still find the segment."""
    r, p = _run(db, ['{"terms": []}',
                     "metformin maximum daily dose renal impairment",
                     ANS, JUDGE], key="rf1")
    assert r.status == "done", (r.status, r.error)
    assert "maximum daily dose" in p.prompts[1].lower() or "كلمات البحث" in p.prompts[1], "the retry uses the simpler prompt"
    assert p.calls == 4, f"rewrite, retry, answer, judge: got {p.calls} calls"


def test_unreadable_rewrite_json_is_retried_once(db):
    r, p = _run(db, ["I am not sure, sorry.", "metformin 1000 mg renal impairment", ANS, JUDGE], key="rf2")
    assert r.status == "done", (r.status, r.error)


def test_both_rewrites_empty_falls_through_to_the_semantic_path(db):
    """No terms at all: the embeddings decide, and when they name the segment the answer is produced from it."""
    seg_two = None
    real = embed.hybrid_hits_ex

    def fake(db_, lecture, segs, question, lexical, k):
        nonlocal seg_two
        seg_two = next(s for s in segs if "metformin" in s.text)
        return [seg_two], "ok"
    embed.hybrid_hits_ex = fake
    try:
        r, p = _run(db, ['{"terms": []}', '{"terms": []}', ANS, JUDGE], key="rf3")
    finally:
        embed.hybrid_hits_ex = real
    assert r.status == "done", (r.status, r.error)
    assert seg_two is not None, "the semantic path must be asked before any refusal"
    assert p.calls == 4


def test_a_refusal_needs_the_semantic_path_and_says_it_is_technical(db):
    """Embeddings are configured but the call failed: the reason must be technical, not "the answer is not here"."""
    real = embed.hybrid_hits_ex

    def api_down(db_, lecture, segs, question, lexical, k):
        return None, "api_failed"
    embed.hybrid_hits_ex = api_down
    try:
        r, p = _run(db, ['{"terms": []}', '{"terms": []}'], key="rf4")
    finally:
        embed.hybrid_hits_ex = real
    assert r.status == "abstained" and r.error == "semantic_unavailable", (r.status, r.error)


def test_no_embeddings_configured_is_still_a_plain_refusal(db):
    """A platform with no embeddings configured has nothing broken: the refusal keeps its normal reason."""
    real = embed.hybrid_hits_ex

    def no_creds(db_, lecture, segs, question, lexical, k):
        return None, "no_credentials"
    embed.hybrid_hits_ex = no_creds
    try:
        r, p = _run(db, ['{"terms": []}', '{"terms": []}'], key="rf6")
    finally:
        embed.hybrid_hits_ex = real
    assert r.status == "abstained" and r.error == "nothing_retrieved", (r.status, r.error)


def test_the_semantic_rejection_is_still_a_normal_abstain(db):
    """When the embeddings ran and nothing was close, the honest answer is still nothing_retrieved."""
    real = embed.hybrid_hits_ex

    def rejected(db_, lecture, segs, question, lexical, k):
        return None, "rejected"
    embed.hybrid_hits_ex = rejected
    try:
        r, p = _run(db, ['{"terms": []}', '{"terms": []}'], key="rf5")
    finally:
        embed.hybrid_hits_ex = real
    assert r.status == "abstained" and r.error == "nothing_retrieved", (r.status, r.error)
