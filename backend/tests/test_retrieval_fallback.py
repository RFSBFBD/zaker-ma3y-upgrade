"""The retrieval path on a lecture whose answer the words alone cannot find.

Measured 2026-12-09 on a 150-paragraph English lecture with an Arabic question: the rewrite call answered
`{"terms": []}`, retrieval stayed empty, and the pipeline refused with `nothing_retrieved` although the answer was in
the lecture. These tests pin the fix: the embedding ranking runs first and costs no model call, an empty or unreadable
rewrite is retried once with a simpler prompt, and a refusal is only allowed once the embedding path has actually run,
with a technical failure reported as a technical failure.
"""
from __future__ import annotations
import json

import pytest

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


@pytest.fixture
def semantic(monkeypatch):
    """Replace the embedding ranking with a chosen answer, and hand back the segments it was given."""

    def install(result):
        seen = {}

        def fake(db_, lecture, segs, question, lexical, k):
            seen["asked"] = True
            if result != "hit":                  # a reason with no hits: "rejected", "api_failed", "no_credentials"
                return None, result
            seen["hit"] = next(s for s in segs if "metformin" in s.text)
            return [seen["hit"]], "ok"

        monkeypatch.setattr(embed, "hybrid_hits_ex", fake)
        return seen

    return install


def test_the_embedding_ranking_goes_first_and_costs_no_rewrite_call(db, semantic):
    """A question in another language is answered by the embeddings alone: no rewrite, no retry, two calls."""
    seen = semantic("hit")
    r, p = _run(db, [ANS, JUDGE], key="rf0")
    assert r.status == "done", (r.status, r.error)
    assert seen.get("hit") is not None, "the embedding ranking must be asked before anything else"
    assert p.calls == 2, f"answer and judge only: got {p.calls} calls"
    assert not any("كلمات البحث" in q for q in p.prompts), "no rewrite call was needed"


def test_an_empty_rewrite_is_retried_with_a_simpler_prompt(db, semantic):
    """The model sometimes answers {"terms": []}. One retry with plain words must still find the segment."""
    semantic("rejected")        # the embeddings ran and found nothing close, so the rewrite is the next attempt
    r, p = _run(db, ['{"terms": []}',
                     "metformin maximum daily dose renal impairment",
                     ANS, JUDGE], key="rf1")
    assert r.status == "done", (r.status, r.error)
    assert "maximum daily dose" in p.prompts[1].lower() or "كلمات البحث" in p.prompts[1], "the retry uses the simpler prompt"
    assert p.calls == 4, f"rewrite, retry, answer, judge: got {p.calls} calls"


def test_unreadable_rewrite_json_is_retried_once(db, semantic):
    semantic("rejected")
    r, p = _run(db, ["I am not sure, sorry.", "metformin 1000 mg renal impairment", ANS, JUDGE], key="rf2")
    assert r.status == "done", (r.status, r.error)


def test_a_failed_embedding_path_makes_the_refusal_technical(db, semantic):
    """Embeddings are configured but the call failed: the reason must be technical, not "the answer is not here"."""
    semantic("api_failed")
    r, p = _run(db, ['{"terms": []}', '{"terms": []}'], key="rf4")
    assert r.status == "abstained" and r.error == "semantic_unavailable", (r.status, r.error)


def test_no_embeddings_configured_is_still_a_plain_refusal(db, semantic):
    """A platform with no embeddings configured has nothing broken: the refusal keeps its normal reason."""
    semantic("no_credentials")
    r, p = _run(db, ['{"terms": []}', '{"terms": []}'], key="rf6")
    assert r.status == "abstained" and r.error == "nothing_retrieved", (r.status, r.error)


def test_the_semantic_rejection_is_still_a_normal_abstain(db, semantic):
    """When the embeddings ran and nothing was close, the honest answer is still nothing_retrieved."""
    semantic("rejected")
    r, p = _run(db, ['{"terms": []}', '{"terms": []}'], key="rf5")
    assert r.status == "abstained" and r.error == "nothing_retrieved", (r.status, r.error)


def test_the_retry_is_skipped_when_the_run_cannot_afford_it(db, semantic):
    """At the default cap of 3 there is room for rewrite + answer + judge only: the retry is skipped, not spent."""
    semantic("rejected")
    r, p = _run(db, ['{"terms": []}'], key="rf7", llm_cap="3")
    assert r.status == "abstained", (r.status, r.error)
    assert p.calls == 1, f"one rewrite call and no retry at a cap of 3: got {p.calls}"
