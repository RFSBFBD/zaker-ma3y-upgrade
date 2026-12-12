"""Bounded agent workflow.

Goal -> deterministic plan -> typed steps that call registered tools -> grounding check -> result.

Design rules (each one is enforced in code and covered by a test):
  * The plan is chosen by plain code from the goal and the student's profile. No model call is spent
    deciding what to do; models are used only INSIDE tools that need language ability.
  * Every tool is registered with a kind: local (free), llm (budgeted), disabled (refused).
  * Hard limits per run: max steps, max model calls, one retry on transient provider errors.
  * Every step is checkpointed in the database (agent_steps). A resumed run skips completed steps.
  * Every model call reserves budget first (budget.reserve) and releases it if the call fails or abstains.
  * Anything over the approval cost threshold pauses the run for an admin (human approval gate).
  * Results must pass the grounding check; otherwise the run abstains instead of guessing.
"""
from __future__ import annotations
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import untrusted
from ..core.settings_store import get_num
from ..faculties.registry import POLICY_VERSION, Profile, policy_for
from ..models import AgentRun, AgentStep, AiCache, AuditLog, ChatMessage, Lecture, User
from . import budget
from .state_schema import validate_output
from .provider import AiProvider, InsufficientCredit, ProviderError, QuotaExhausted, TransientProviderError
from .study import (MAX_WINDOWS, expand, StudyPack, local_segments, merge_packs, remap_pack, split_windows, parse_quiz, parse_cards, parse_external, Segment, cache_key, estimate_tokens, numbered, parse_answer, answer_object, cites_ok, parse_pack, retrieve, is_broad, BROAD_K,
                    segment_transcript, support_ratio, WEAK_BELOW)

ABSTAIN_TEXT = "مش لاقي الإجابة دي في المحاضرة دي، فمش هخمّن. جرّب تسأل بصيغة تانية أو راجع مصدرك."
# A search that could not run is not an answer that is missing. The student hears that it is technical, and the run is
# counted with the infrastructure failures instead of against the answer quality.
TECH_ABSTAIN_TEXT = "حصلت مشكلة تقنية في البحث دلوقتي، فمش هخمّن. جرّب تاني بعد شوية."


def _gate(text: str, allowed_urls: tuple[str, ...] = (), allow_links: bool = False) -> None:
    """The output gate: refuse a model output that leaks the rules or carries a link the source lacks."""
    reason = untrusted.violation(text, allowed_urls, allow_links)
    if reason:
        raise Abstain(f"output_blocked:{reason}")


def _gate_pack(pack: dict[str, Any]) -> None:
    _gate("\n".join([i.get("text", "") for i in pack.get("summary", [])]
                    + [i.get("text", "") for i in pack.get("explanation", [])]
                    + [str(x) for x in pack.get("brainstorm", [])]))
OUT_TOKENS_PACK = 3500
OUT_TOKENS_ANSWER = 800
PROMPT_OVERHEAD = 700

PACK_INSTRUCTIONS = """طلعلي JSON فقط بالشكل ده (من غير أي كلام برا الـJSON):
{"summary":[{"text":"نقطة","cites":[1],"important":false}],
 "explanation":[{"title":"عنوان","text":"شرح مبسط","cites":[1,2]}],
 "map":{"root":"موضوع المحاضرة","nodes":[{"id":"a","label":"فرع","parent":"root"},{"id":"b","label":"فرع فرعي","parent":"a"}]},
 "brainstorm":["سؤال تفكير يخلي الطالب يربط الأفكار"]}
قواعد: علّم important=true على 2 لـ 5 نقاط بس من الملخص، وهي أهم الحاجات اللي لازم تتحفظ. كل عنصر في summary وexplanation لازم يكون معاه cites بأرقام مقاطع موجودة. الخريطة بحد أقصى 3 مستويات. brainstorm أسئلة فهم مش إجابات.

الخريطة على مستوى الموضوع، مش العنصر: عقدة واحدة لكل موضوع أو مجموعة الطالب يقدر يسأل عليها سؤال مفهوم (4 لـ 10 عقد، مفيش عقدة لعنصر واحد).
- لو المحاضرة فيها قائمة عناصر متشابهة (العضلة 1 تنشأ من…، العضلة 2 تنشأ من…، العضلة 3…)، اكتب عقدة واحدة باسم المجموعة زي «عضلات البطن»، وبحد أقصى عقدتين توضح التقسيم زي «العضلات 1‑12» و«العضلات 13‑24». ممنوع عقدة لكل عنصر من القائمة.
- ممنوع تكرر عنوان المحاضرة كعقدة، وممنوع عقدتين بنفس الاسم.
- اسم العقدة موضوع حقيقي (زي «الأضلاع والفقرة الصدرية»)، مش رقم ولا «جزء 1»."""


# Goals the platform runs on its own (processing an uploaded lecture). Their model calls are our cost, not the
# student's hourly allowance; everything else is something the student asked for.
BACKGROUND_GOALS = frozenset({"study_pack"})


class StepFailed(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Abstain(Exception):
    def __init__(self, reason: str, payload: dict[str, Any] | None = None):
        super().__init__(reason)
        self.reason, self.payload = reason, payload or {}


class PauseForApproval(Exception):
    pass


@dataclass
class Ctx:
    db: Session
    provider: AiProvider | None
    user: User
    run: AgentRun
    lecture: Lecture | None
    args: dict[str, Any]
    state: dict[str, Any]
    segs: list[Segment] = field(default_factory=list)
    seg_map: dict[int, dict[str, Any]] = field(default_factory=dict)   # multi-lecture question: global segment number -> {lecture_id, n, title}
    sleep: Callable[[float], None] = time.sleep
    step_cost: float = 0.0

    @property
    def profile(self) -> Profile:
        return Profile(self.user.faculty_id, self.user.faculty_other, self.user.level, self.user.stage)

    def llm(self, step: str, kind: str, units: float, est: float, call: Callable[[], Any]) -> Any:
        """The only way a tool reaches a model: cap check, budget reservation, one retry, ledger settle."""
        assert self.provider is not None
        if self.run.llm_calls >= int(get_num(self.db, "max_llm_calls_per_run")):
            raise StepFailed("llm_call_limit")
        attempt = int(self.state.get("attempt", 1))
        r = budget.reserve(self.db, self.user, kind, units, est, f"run{self.run.id}:{step}:{attempt}", self.run.id,
                       source="background" if self.run.goal in BACKGROUND_GOALS else "user")
        if not r.ok:
            raise StepFailed(r.reason or "budget")
        if r.duplicate:
            raise StepFailed("duplicate_in_flight")
        self.run.llm_calls += 1
        self.db.commit()  # persist the reservation and the call counter before the network call
        res = None
        for tries in (1, 2):
            try:
                res = call()
                break
            except TransientProviderError:
                if tries == 2:
                    budget.release(self.db, r.id or 0)
                    self.db.commit()
                    raise StepFailed("provider_error")
                self.sleep(1.0)
            except InsufficientCredit:
                budget.release(self.db, r.id or 0)
                self.db.commit()
                raise StepFailed("insufficient_credit")   # a wallet, not a fault: stop now, do not retry or switch model
            except QuotaExhausted:
                budget.release(self.db, r.id or 0)
                self.db.commit()
                # Not a fault and not "busy": the free allowance for today is spent, and the student is told exactly that.
                raise StepFailed("ai_quota_exhausted")
            except ProviderError:
                budget.release(self.db, r.id or 0)
                self.db.commit()
                raise StepFailed("provider_error")
        cost = self.provider.estimate_cost(res.tokens_in, res.tokens_out)
        budget.finalize(self.db, r.id or 0, cost, self.provider.name, self.provider.model, res.tokens_in, res.tokens_out)
        self.run.cost_usd += cost
        self.step_cost += cost
        return res

    def release_last(self) -> None:
        pass


@dataclass
class Tool:
    name: str
    description: str
    kind: str  # local | llm | disabled
    fn: Callable[[Ctx], dict[str, Any]]
    disabled_reason: str = ""


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, kind: str = "local", disabled_reason: str = ""):
    def deco(fn: Callable[[Ctx], dict[str, Any]]):
        REGISTRY[name] = Tool(name, description, kind, fn, disabled_reason)
        return fn
    return deco


# ------------------------------------------------------------------ tools: study pack
@tool("load_lecture", "Load the lecture and check ownership and transcript")
def t_load_lecture(c: Ctx) -> dict[str, Any]:
    if not c.lecture or c.lecture.user_id != c.user.id:
        raise StepFailed("lecture_not_found")
    if not c.lecture.transcript:
        raise StepFailed("no_transcript")
    return {"n_chars": len(c.lecture.transcript)}


@tool("segment", "Split the transcript into numbered segments")
def t_segment(c: Ctx) -> dict[str, Any]:
    if not c.segs:
        raise StepFailed("empty_transcript")
    return {"n_segs": len(c.segs)}


def _pack_key(c: Ctx) -> str:
    # The key covers policy version, student profile and content. It deliberately does not include the model
    # name, so a stored result stays usable when no AI key is configured. Bump POLICY_VERSION to invalidate.
    u = c.user
    return cache_key(POLICY_VERSION, u.id, u.faculty_id, u.faculty_other or "", u.level, u.stage, "pack", c.lecture.transcript if c.lecture else "")


@tool("cache_lookup", "Reuse an identical earlier result instead of calling a model")
def t_cache_lookup(c: Ctx) -> dict[str, Any]:
    row = c.db.get(AiCache, _pack_key(c))
    if row:
        budget.record_cache_hit(c.db, c.user, "process", c.run.id)
        return {"pack": row.value, "cached": True}
    return {"cached": False}


@tool("require_provider", "Stop early and honestly when no AI key is configured")
def t_require_provider(c: Ctx) -> dict[str, Any]:
    if c.state.get("cached"):
        return {"_skip": "cached"}
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    return {}


@tool("estimate_cost", "Estimate the cost of the model call before making it")
def t_estimate_cost(c: Ctx) -> dict[str, Any]:
    if c.state.get("cached"):
        return {"_skip": "cached"}
    assert c.provider
    wins = split_windows(c.segs)
    n = len(wins)
    if n > MAX_WINDOWS:
        raise StepFailed("lecture_too_long")
    # The per-run call cap is a cost guard, not a size limit. A long lecture is studied in slices: this run takes the
    # next `cap` windows, carries the finished slices forward, and queues the next slice as its own run. No window is
    # ever paid for twice and the cap itself is never raised.
    cap = max(1, int(get_num(c.db, "max_llm_calls_per_run")))
    win_from = max(0, min(int(c.state.get("win_from") or 0), n))
    win_to = min(n, win_from + cap)
    if win_to <= win_from:
        raise StepFailed("lecture_needs_more_calls")
    slice_segs = [sg for w in wins[win_from:win_to] for sg in w]
    k = win_to - win_from
    est = c.provider.estimate_cost(estimate_tokens(numbered(slice_segs)) + PROMPT_OVERHEAD * k, OUT_TOKENS_PACK * k)
    return {"est_cost": round(est, 6), "win_from": win_from, "win_to": win_to, "more": win_to < n}


@tool("approval_gate", "Pause for an admin when the estimated cost is over the approval threshold")
def t_approval_gate(c: Ctx) -> dict[str, Any]:
    if c.state.get("cached"):
        return {"_skip": "cached"}
    if c.state.get("est_cost", 0) > get_num(c.db, "approval_cost_threshold_usd") and not c.run.state.get("approved"):
        raise PauseForApproval()
    return {}


@tool("generate_pack", "One model call: summary, explanation, content map, brainstorming questions", kind="llm")
def t_generate_pack(c: Ctx) -> dict[str, Any]:
    if c.state.get("cached"):
        return {"_skip": "cached"}
    assert c.provider
    system, _ = policy_for(c.profile)
    all_wins = split_windows(c.segs)
    win_from = int(c.state.get("win_from") or 0)
    win_to = int(c.state.get("win_to") or len(all_wins))
    wins = all_wins[win_from:win_to] or all_wins[:1]
    if len(all_wins) == 1:
        prompt = f"{PACK_INSTRUCTIONS}\n\n{untrusted.wrap('lecture_segments', numbered(c.segs))}"
        res = c.llm("generate_pack", "process", 0, c.state.get("est_cost", 0.0),
                    lambda: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
        pack = parse_pack(res.text, c.segs)
        if pack:
            _gate_pack(pack.model_dump())
        return {"pack": pack.model_dump() if pack else None}
    parts = []
    per = c.state.get("est_cost", 0.0) / len(wins)
    for i, w in enumerate(wins):
        loc = local_segments(w)
        prompt = (f"{PACK_INSTRUCTIONS}\n\nده الجزء {win_from + i + 1} من {len(all_wins)} من المحاضرة. لخّص الجزء ده بس.\n"
                  f"{untrusted.wrap('lecture_segments', numbered(loc))}")
        res = c.llm(f"generate_pack_{win_from + i + 1}", "process", 0, per,
                    lambda prompt=prompt: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
        part = parse_pack(res.text, loc)
        if not part:
            raise StepFailed("bad_model_output")  # one bad part fails the whole pack: never persist a partial lecture as complete
        _gate_pack(part.model_dump())
        parts.append(remap_pack(part, w))
    return {"pack": merge_packs(parts).model_dump()}


@tool("verify_pack", "Check citations and lexical support; decide whether one repair call is justified")
def t_verify_pack(c: Ctx) -> dict[str, Any]:
    pack = c.state.get("pack")
    if c.state.get("cached"):
        return {"_skip": "cached"}
    if not pack:
        return {"needs_repair": True, "repair_reason": "invalid_or_empty_output"}
    items = pack["summary"] + pack["explanation"]
    weak = sum(1 for i in items if i.get("weak"))
    return {"weak": weak, "needs_repair": bool(items) and weak * 2 > len(items), "repair_reason": "mostly_weak_support"}


@tool("repair_pack", "At most one repair call, only when verification asked for it", kind="llm")
def t_repair_pack(c: Ctx) -> dict[str, Any]:
    if not c.state.get("needs_repair") or c.state.get("cached") or len(split_windows(c.segs)) > 1:  # no repair for multi-part packs: weak items stay flagged
        return {"_skip": "not_needed"}
    assert c.provider
    system, _ = policy_for(c.profile)
    prompt = (f"{PACK_INSTRUCTIONS}\n\nالمحاولة السابقة ({c.state.get('repair_reason')}) مرفوضة. "
              "اكتب كل نقطة بكلمات قريبة من المقطع اللي بتستشهد بيه وبأرقام صحيحة فقط.\n"
              f"{untrusted.wrap('lecture_segments', numbered(c.segs))}")
    res = c.llm("repair_pack", "process", 0, c.state.get("est_cost", 0.0),
                lambda: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
    pack = parse_pack(res.text, c.segs)
    if not pack:
        raise StepFailed("bad_model_output")
    _gate_pack(pack.model_dump())
    return {"pack": pack.model_dump(), "repaired": True}


@tool("persist_pack", "Save the verified study pack on the lecture and in the cache")
def t_persist_pack(c: Ctx) -> dict[str, Any]:
    pack = c.state.get("pack")
    if not pack:
        raise StepFailed("bad_model_output")
    assert c.lecture
    done = list(c.state.get("done_packs") or [])
    if c.state.get("more"):
        # A long lecture is studied in slices. Keep this slice, queue the next one as its own run, and only call the
        # lecture ready when the last slice lands.
        parts = done + [pack]
        win_to = int(c.state.get("win_to") or 0)
        c.lecture.status, c.lecture.error = "processing", None
        c.lecture.pack = {"partial_parts": parts, "win_to": win_to}   # progress survives a crash or a restart
        c.lecture.pack_bytes = 0
        from ..jobs.queue import enqueue
        enqueue(c.db, "study_pack", {"lecture_id": c.lecture.id, "win_from": win_to, "done_packs": parts},
                f"pack:{c.lecture.id}:w{win_to}")
        c.db.commit()
        return {"saved": False, "more": True, "win_to": win_to}
    if done:
        pack = merge_packs([StudyPack(**p) for p in done] + [StudyPack(**pack)]).model_dump()
    c.lecture.pack = pack
    c.lecture.pack_bytes = len(json.dumps(pack, ensure_ascii=False).encode())
    c.lecture.status = "ready"
    if c.lecture.error != "similar_content":   # a note about similar content is not an error: keep it
        c.lecture.error = None
    from ..core.push import push_user
    push_user(c.db, c.user.id, "نبراس", "المحاضرة جاهزة. تقدر تذاكرها دلوقتي.", f"/محاضرة/{c.lecture.id}")   # generic text only, never the lecture's content
    if not c.state.get("cached") and c.provider:
        c.db.merge(AiCache(hash=_pack_key(c), user_id=c.user.id, lecture_id=c.lecture.id, value=pack))
    return {}


# ------------------------------------------------------------------ tools: question answering
@tool("retrieve_segments", "Find the lecture segments that match the question (no model call)")
def t_retrieve(c: Ctx) -> dict[str, Any]:
    if not c.lecture or c.lecture.user_id != c.user.id or not c.lecture.transcript:
        raise StepFailed("lecture_not_found")
    if c.state.get("whole"):  # summaries cover the lecture: evenly spaced segments, no keyword search
        step = max(1, len(c.segs) // 8)
        return {"hits": [x.n for x in c.segs[::step][:8]]}
    broad = is_broad(c.state["question"])
    hits = retrieve(c.segs, c.state["question"], BROAD_K if broad else 5)
    # Whether the embedding path really ran on this lecture, and whether it was asked at all. A refusal may only say
    # "the answer is not in this lecture" after the embeddings have been consulted; if they could not run, that is a
    # technical failure and it must not be reported as an absent answer.
    semantic = {"tried": False, "ran": False, "reason": "not_tried"}

    def try_semantic() -> list:
        """Merge the word ranking with the embedding ranking, once per question. [] when it cannot run."""
        if semantic["tried"] or c.seg_map or broad:
            return []
        from . import embed
        semantic["tried"] = True
        hy, why = embed.hybrid_hits_ex(c.db, c.lecture, c.segs, c.state["question"], hits, 5)
        semantic["ran"] = why in ("ok", "rejected")     # "rejected" = it ran and nothing was close enough
        semantic["reason"] = why
        return hy or []

    def rewrite_then_retrieve() -> list:
        """The question is in another language than the lecture: a cheap call turns it into search terms in the
        lecture's language. Terms are used only for retrieval; the answer is still checked by the normal gates.

        A rewrite that comes back with no usable terms is retried once with a simpler prompt, because the model
        sometimes answers {"terms": []} (measured 2026-12-09 on a 150-segment lecture: one empty answer turned a
        lecture that contained the answer into a refusal)."""
        from ..learning import xcheck
        system, _ = policy_for(c.profile)
        sample = c.segs[0].text if c.segs else ""
        attempts = ((xcheck.rewrite_prompt, True), (xcheck.simple_rewrite_prompt, False))   # (prompt builder, json mode)
        cap = max(1, int(get_num(c.db, "max_llm_calls_per_run")))
        for i, (builder, json_mode) in enumerate(attempts, start=1):
            if i > 1 and c.run.llm_calls + 2 >= cap:
                # The retry is one more model call, and a cross-language answer already needs the rewrite, the answer
                # and the judge. With no room for all of them the retry is skipped and the embedding path decides,
                # rather than spending the last call and failing the run on the answer itself.
                break
            prompt = builder(c.state["question"], sample)
            est = c.provider.estimate_cost(estimate_tokens(prompt) + 50, 80)  # type: ignore[union-attr]
            # Each attempt needs its own step name: the budget reservation is keyed by (run, step, attempt), so reusing
            # "rewrite_query" for the retry is refused as a duplicate in flight.
            step = "rewrite_query" if i == 1 else "rewrite_query_retry"
            res = c.llm(step, "question", 1, est,
                        lambda p=prompt, j=json_mode: c.provider.generate(system, p, json_mode=j))  # type: ignore[union-attr]
            terms = xcheck.parse_terms_loose(res.text)
            if terms:
                found = retrieve(c.segs, " ".join(terms), 5)
                if found:
                    return found
        return []

    if not c.seg_map and not broad:
        # The embedding ranking goes first, as it always did: it costs no model call, and for a question in another
        # language it is the strongest path. What is new is that hybrid_hits_ex also says whether it ran, so a
        # technical failure is reported as one instead of being dressed up as an absent answer.
        hits = try_semantic() or hits
    if not hits and c.provider is not None:
        from ..learning import xcheck
        if xcheck.is_cross(c.state["question"], "\n".join(s.text for s in c.segs[:5])):
            hits = rewrite_then_retrieve()
    if not hits and not semantic["tried"]:
        # No embedding path on this run (a multi-part lecture, or a broad question): it is still the last real attempt
        # before a refusal, and a refusal may only happen once it has actually run.
        hits = try_semantic()
    if not hits:
        if semantic["reason"] == "api_failed":
            # The embeddings are configured but the call failed: a technical failure, not an absent answer. A platform
            # with no embeddings configured at all is not a failure, so that case keeps the plain refusal.
            raise Abstain("semantic_unavailable")
        raise Abstain("nothing_retrieved")
    return {"hits": [h.n for h in expand(hits, c.segs)]}


@tool("generate_answer", "One model call that must answer only from the retrieved segments", kind="llm")
def t_generate_answer(c: Ctx) -> dict[str, Any]:
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    by_n = {s.n: s for s in c.segs}
    ctx_segs = [by_n[n] for n in c.state["hits"]]
    body = numbered(ctx_segs)
    est = c.provider.estimate_cost(estimate_tokens(body) + estimate_tokens(c.state["question"]) + PROMPT_OVERHEAD, OUT_TOKENS_ANSWER)
    system, _ = policy_for(c.profile)
    from ..learning.intent import STYLE
    style = STYLE.get(c.state.get("intent", "ask"), "")
    from ..learning.lang import instruction as lang_instruction
    from ..learning.modes import DEPTHS, SUMMARY_MODES
    style = f"{style}\n{SUMMARY_MODES.get(c.state.get('mode', ''), '')}\n{DEPTHS.get(c.state.get('depth', ''), '')}\n{lang_instruction(c.state.get('lang'))}".strip()
    prompt = (f"{untrusted.wrap('student_question', c.state['question'][:600])}\n{style}\n\n"
              'جاوب فقط من المقاطع دي. طلعلي JSON فقط: {"answer":"...","cites":[أرقام],"supported":true}، وممنوع أي مفاتيح تانية جوه الـ JSON. '
              f"اكتب الإجابة كاملة جوه حقل answer كنص واحد (بما فيها أي خطوات أو نقاط)، ولا تنهيها بنقطتين من غير ما تكتب اللي بعدها. الإجابة الكاملة معناها إنك تغطي السؤال كله: لو محتاج ٣ جمل أو خطوات اكتبهم كلهم، وممنوع ترد بجملة واحدة مختصرة إلا لو السؤال فعلاً إجابته كلمة واحدة. الدقة الطبية: ممنوع تضيف أي تشريح أو وظيفة عضو أو علاقة بين أعضاء مش مذكورة حرفيًا في المقاطع؛ لو التفصيلة المهمة مش في المحاضرة قول إنها مش موجودة في المحاضرة بدل ما تخمّن. كل جملة فيها معلومة لازم يكون ليها رقم مقطع من المقاطع في cites، وممنوع تستشهد بمقطع مش فيه المعلومة. لو الإجابة مش في المقاطع خلي supported=false. ولو السؤال بيسأل عن جانب محدد (زي حالة أو شخص أو مكان أو سبب) مش مذكور في المقاطع، خلي supported=false حتى لو المقاطع بتتكلم عن الموضوع العام.\n{untrusted.wrap('lecture_segments', body)}")
    allowed_n = ", ".join(str(s.n) for s in ctx_segs)
    prompt = f"{prompt}\nالأرقام المسموحة في cites هي دي بس: [{allowed_n}]، وأي رقم غيرهم مش موجود."
    retry_prompt = (f"{prompt}\n\nمهم: الرد JSON بس بالشكل ده بالحرف "
                    '{"answer": "الإجابة كاملة هنا", "cites": [أرقام المقاطع], "supported": true} — '
                    "وممنوع أي مفاتيح تانية، وممنوع تكتب تحليلك أو تفكيرك جوه الـ JSON، وممنوع أي كلام قبل الـ JSON أو بعده.")

    def ask():
        """One call, plus one retry when the reply carries no answer object at all: the model wrote its reasoning into the
        JSON and never emitted answer/supported (a real call, 2026-12-08). A supported=false verdict is an answer, so it
        is never retried — the retry repairs the shape, it does not argue with the model's judgment."""
        r = c.provider.generate(system, prompt, json_mode=True)  # type: ignore[union-attr]
        o = answer_object(r.text)
        # Retry when the reply has no answer object, or when it claims support but cites only numbers the model was never
        # given (a real call cited [2] when only [1] was retrieved, and the citation filter emptied it into an abstain).
        if o is None or (o.get("supported") is True and not cites_ok(o, ctx_segs)):
            c.state["answer_retries"] = int(c.state.get("answer_retries", 0)) + 1
            r = c.provider.generate(system, retry_prompt, json_mode=True)  # type: ignore[union-attr]
        return r

    res = c.llm("generate_answer", "question", 1, est, ask)
    ans = parse_answer(res.text, ctx_segs)
    if ans:
        _gate(ans.answer)
        note_wrong_language(c.provider, c.state.get("question") or "", ans.answer)
    return {"answer": ans.model_dump() if ans else None}


def note_wrong_language(provider, question: str, answer: str) -> str:
    """A wrong-language answer is the model's failure, not the student's problem: record it on the key that served it, so
    the health score - and with it the distribution share - drops on production traffic without anyone editing a number.
    Returns the label that was charged, or "" when the languages match or cannot be told apart."""
    try:
        from ..learning import lang
        want, got = lang.of_text(question), lang.of_text(answer)
        if not want or not got or want == got:
            return ""
        cand = getattr(provider, "served", None)
        label = getattr(cand, "label", "") or getattr(provider, "name", "")
        if not label:
            return ""
        from . import health
        health.BOARD.fail(label, "wrong_language")
        return label
    except Exception:  # noqa: BLE001 - a scoring note must never break an answer
        return ""


@tool("verify_answer", "Abstain unless the answer cites real retrieved segments and shares support with them")
def t_verify_answer(c: Ctx) -> dict[str, Any]:
    ans = c.state.get("answer")
    if not ans:
        raise Abstain("unsupported_or_invalid")
    by_n = {s.n: s for s in c.segs}
    cited = [by_n[n] for n in ans["cites"] if n in by_n]
    from ..learning import xcheck
    src = "\n".join(x.text for x in cited)
    if xcheck.is_cross(ans["answer"], src):
        # different script from the source: lexical overlap is meaningless, so a number anchor plus a judge call decide.
        # Numbers must appear in the segments the model was given (an invented figure abstains before the judge). Latin
        # terms go to the judge instead: a correct Arabic answer reuses medical terms that a cheap lexical check cannot
        # fairly judge (it abstained on answers that were right), and the judge is a separate fail-closed call.
        context = "\n".join(by_n[n].text for n in c.state.get("hits", []) if n in by_n) or src
        if xcheck.unanchored(ans["answer"], context, terms=False):
            raise Abstain("unanchored_claim")
        return {"cross": True}
    ratio = support_ratio(ans["answer"], cited)
    if ratio < 0.05:
        # A long correct answer that cites one short segment scores near zero on that segment alone. Before abstaining,
        # measure against everything the model was given, and refuse outright if the answer carries a number the context
        # does not have: a wider denominator must not let an invented figure through.
        context = [by_n[n] for n in c.state.get("hits", []) if n in by_n] or cited
        if xcheck.unanchored(ans["answer"], "\n".join(x.text for x in context), terms=False):
            raise Abstain("unanchored_claim")
        ratio = support_ratio(ans["answer"], context)
        if ratio < 0.05:
            raise Abstain("no_lexical_support")
    return {"support": round(ratio, 3)}

@tool("verify_cross_language", "Judge call for answers whose language differs from the cited source; fails closed", kind="llm")
def t_verify_cross(c: Ctx) -> dict[str, Any]:
    if not c.state.get("cross"):
        return {"_skip": "same_language"}
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    from ..learning import xcheck
    ans = c.state["answer"]
    by_n = {s.n: s for s in c.segs}
    # Judge against everything the model was given, not only the cited segments. A PDF page header is often Arabic
    # ("## صفحة 1") while its body is English, so a citation that lands on the header makes the pair look cross-language
    # and hands the judge a header with no claim in it: a correct English answer was abstained on that way. The number
    # anchor in verify_answer already checks this same wider set, so the judge sees no segment the gate has not seen.
    nums = list(dict.fromkeys([*c.state.get("hits", []), *ans["cites"]]))
    body = numbered([by_n[n] for n in nums if n in by_n])
    prompt = xcheck.judge_prompt(ans["answer"], body)
    system, _ = policy_for(c.profile)
    est = c.provider.estimate_cost(estimate_tokens(body) + estimate_tokens(ans["answer"]) + PROMPT_OVERHEAD, 60)
    retry_prompt = f"{prompt}\n\n{xcheck.JUDGE_SHAPE_REMINDER}"

    def ask_judge():
        """One call, plus one retry when the model answers without the verdict object (a reasoning model sometimes
        replies in prose). Bounded at two calls, and a real "no" verdict is never retried: a no is an answer."""
        r = c.provider.generate(system, prompt, json_mode=True)  # type: ignore[union-attr]
        if xcheck.judge_object(r.text) is None:
            r = c.provider.generate(system, retry_prompt, json_mode=True)  # type: ignore[union-attr]
        return r

    res = c.llm("verify_cross_language", "question", 1, est, ask_judge)
    verdict = xcheck.judge_verdict(res.text)
    if verdict is None:
        raise Abstain("cross_language_not_verified")      # no verdict at all: still fail closed
    if verdict.get("contradicted") is True:
        raise Abstain("cross_language_contradicted")      # the source contradicts it: refuse, that is a wrong answer
    if verdict.get("supported") is not True:
        # "Could not confirm" is not "wrong". Measured 2026-12-09 on the free path: 3 of 20 answers that were correct and
        # cited the right segment came back supported=false, contradicted=false, while the one answer that was actually
        # wrong (it invented "24 hours") had already been caught by the number gate above. So the answer is kept and the
        # run is marked, so the admin can count how many answers reach a student this way and how many turn out wrong.
        c.run.state = {**(c.run.state or {}), "judge_unconfirmed": True}
    return {"judged": True}


@tool("persist_answer", "Save the exchange in the lecture chat")
def t_persist_answer(c: Ctx) -> dict[str, Any]:
    ans = c.state["answer"]
    assert c.lecture
    c.db.add(ChatMessage(lecture_id=c.lecture.id, user_id=c.user.id, role="user", content=c.state["question"]))
    if c.seg_map:      # several lectures: no shared cache (the answer depends on the selection); keep where each cite points
        refs = [{"g": n, **c.seg_map[n]} for n in ans["cites"] if n in c.seg_map]
        c.db.add(ChatMessage(lecture_id=c.lecture.id, user_id=c.user.id, role="assistant", content=ans["answer"], cites=ans["cites"], cite_refs=refs))
        return {}
    from ..learning import qa_cache
    cid = qa_cache.store(c.db, c.lecture.id, qa_cache.key_for(c.state["question"], c.state.get("intent", "ask"), c.state.get("lang"), f"{c.state.get('mode', '')}{c.state.get('depth', '')}"),
                         c.state["question"], ans["answer"], ans["cites"])
    c.db.add(ChatMessage(lecture_id=c.lecture.id, user_id=c.user.id, role="assistant", content=ans["answer"], cites=ans["cites"], cache_id=cid))
    return {}


# ------------------------------------------------------------------ tools: external knowledge (opt-in, always labelled, never cited)
EXTERNAL_LABEL = "من خارج المحاضرة: معلومة عامة مش متأكد منها من نص المحاضرة. راجع مرجعك أو دكتورك قبل ما تعتمد عليها."


@tool("generate_external", "One model call: a short general-knowledge answer, not tied to the lecture text", kind="llm")
def t_generate_external(c: Ctx) -> dict[str, Any]:
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    q = c.state["question"][:600]
    est = c.provider.estimate_cost(estimate_tokens(q) + PROMPT_OVERHEAD, OUT_TOKENS_ANSWER)
    system, _ = policy_for(c.profile)
    prompt = (f"{untrusted.wrap('student_question', q)}\n"
              "جاوب من معلوماتك العامة بشكل مختصر ودقيق للطلاب. متألفش مراجع ولا روابط ولا أرقام صفحات. لو مش متأكد قول كده. "
              "متديش نصيحة طبية لحالة حقيقية. JSON فقط: {\"answer\":\"...\",\"confidence\":\"high|medium|low\"}.")
    res = c.llm("generate_external", "question", 1, est, lambda: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
    out = parse_external(res.text)
    if not out:
        raise StepFailed("bad_model_output")
    _gate(out["answer"])
    return {"external": out}


@tool("persist_external", "Save the exchange in the lecture chat, labelled as external knowledge")
def t_persist_external(c: Ctx) -> dict[str, Any]:
    ext = c.state["external"]
    assert c.lecture
    c.db.add(ChatMessage(lecture_id=c.lecture.id, user_id=c.user.id, role="user", content=c.state["question"]))
    c.db.add(ChatMessage(lecture_id=c.lecture.id, user_id=c.user.id, role="assistant", content=ext["answer"], cites=None, source="external"))
    return {}


# ------------------------------------------------------------------ tools: web lookup (outside mode: open sources, labelled, with URLs)
WEB_LABEL = "من خارج المحاضرة: المعلومة دي من ويكيبيديا (CC BY-SA 4.0) مش من نص محاضرتك. راجع مرجعك أو دكتورك قبل ما تعتمد عليها."
WEB_ABSTAIN = "ملقيتش إجابة مدعومة في المصادر المفتوحة على النت (ويكيبيديا). جرّب صياغة تانية أو راجع مرجعك."


@tool("web_search", "Look the question up in Wikipedia (free, no key). Sends only the question text")
def t_web_search(c: Ctx) -> dict[str, Any]:
    from ..core import websearch
    return {"passages": websearch.search(c.state["question"])}


@tool("generate_web", "One model call: answer only from the fetched open passages and cite them by number", kind="llm")
def t_generate_web(c: Ctx) -> dict[str, Any]:
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    ps = c.state.get("passages") or []
    if not ps:
        raise Abstain("web_no_results")
    q = c.state["question"][:600]
    block = "\n".join(f"[{i + 1}] ({p['title']}) {p['text']}" for i, p in enumerate(ps))
    est = c.provider.estimate_cost(estimate_tokens(q + block) + PROMPT_OVERHEAD, OUT_TOKENS_ANSWER)
    system, _ = policy_for(c.profile)
    prompt = (f"{untrusted.wrap('student_question', q)}\n{untrusted.wrap('web_passages', block)}\n"
              "جاوب بإيجاز ودقة من المقاطع دي بس، وحط رقم المقطع [n] بعد كل معلومة. لو الإجابة مش فيها اعمل supported=false. متألفش حاجة. "
              "JSON فقط: {\"answer\":\"...\",\"cites\":[1],\"supported\":true}.")
    res = c.llm("generate_web", "question", 1, est, lambda: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
    ans = parse_answer(res.text, [Segment(i + 1, p["text"]) for i, p in enumerate(ps)])
    if not ans:
        raise Abstain("web_unsupported")
    if support_ratio(ans.answer, [Segment(i + 1, p["text"]) for i, p in enumerate(ps) if i + 1 in ans.cites]) < WEAK_BELOW:
        raise Abstain("web_weak")
    _gate(ans.answer, allowed_urls=tuple(p["url"] for p in ps))
    return {"web_answer": {"answer": ans.answer, "cites": ans.cites}}


@tool("persist_web", "Save the exchange in the chat, labelled as web/external with its source URLs")
def t_persist_web(c: Ctx) -> dict[str, Any]:
    a, ps = c.state["web_answer"], c.state["passages"]
    assert c.lecture
    used = [{"title": ps[i - 1]["title"], "url": ps[i - 1]["url"], "licence": ps[i - 1]["licence"]} for i in a["cites"] if 0 < i <= len(ps)]
    c.db.add(ChatMessage(lecture_id=c.lecture.id, user_id=c.user.id, role="user", content=c.state["question"]))
    c.db.add(ChatMessage(lecture_id=c.lecture.id, user_id=c.user.id, role="assistant", content=re.sub(r"\s*\[\d+\]", "", a["answer"]).strip(), cites=None, source="web", web_sources=used))
    return {}


# ------------------------------------------------------------------ tools: quiz (one question about one concept)
@tool("retrieve_concept", "Find the lecture segments about the concept (no model call)")
def t_retrieve_concept(c: Ctx) -> dict[str, Any]:
    """Never refuse a concept. The study units are the lecture's topics (a list item such as «عضلة 5» belongs to
    «عضلات البطن»), so the search widens instead of failing: the topic, the items folded into it, the nearest topic,
    then the whole lecture. The student is told which one answered (anchor_kind), and the question is saved on that
    anchor so progress lands on a real topic."""
    from ..learning.mastery import canonical_concept, concepts_of, members_of
    from ..learning.clarify import pick_concept
    from .study import keywords
    if not c.lecture or c.lecture.user_id != c.user.id or not c.lecture.transcript:
        raise StepFailed("lecture_not_found")
    asked = str(c.state.get("concept") or "").strip()
    concepts = concepts_of(c.lecture)
    canon = canonical_concept(c.lecture, asked)
    if canon and canon == asked:
        anchor, kind = canon, "concept"
    elif canon:                     # a list item, or another spelling of a topic: answer about the topic
        anchor, kind = canon, "group"
    else:
        near = pick_concept(asked, "", concepts)   # a topic that is not this lecture's, spelled differently
        if near:
            anchor, kind = near, "nearest"
        else:
            anchor, kind = (concepts[0] if concepts else (c.lecture.title or "المحاضرة")), "lecture"
    hits = retrieve(c.segs, anchor, 3)
    if not hits and canon:
        # a grouping node ("hormonal control") may have no words of its own: search the items that were folded into it
        folded = members_of(c.lecture, anchor)
        hits = retrieve(c.segs, " ".join(folded), 3) if folded else []
    if not hits:
        # lecture level: the title and the words that repeat through the lecture
        hits = retrieve(c.segs, f"{c.lecture.title or ''} {' '.join(keywords(c.lecture.transcript))}", 3)
    if not hits:
        hits = list(c.segs[:3])
        kind = "lecture"
    if not hits:
        raise Abstain("nothing_retrieved")
    c.state["concept"], c.state["anchor_kind"] = anchor, kind
    return {"hits": [h.n for h in hits], "anchor": anchor, "anchor_kind": kind}


@tool("generate_quiz", "One model call: one multiple-choice question from the retrieved segments only", kind="llm")
def t_generate_quiz(c: Ctx) -> dict[str, Any]:
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    by_n = {s.n: s for s in c.segs}
    ctx_segs = [by_n[n] for n in c.state["hits"]]
    body = numbered(ctx_segs)
    est = c.provider.estimate_cost(estimate_tokens(body) + PROMPT_OVERHEAD, 500)
    system, _ = policy_for(c.profile)
    from ..learning.adaptive import LEVEL_TEXT
    from ..learning.modes import quiz_type_text
    prompt = (f"{untrusted.wrap('concept', c.state['concept'], limit=400)}\n{LEVEL_TEXT.get(c.state.get('level', 'foundation'), '')}\n"
              'من المقاطع دي بس. JSON فقط: {"question":"...","options":["أ","ب","ج","د"],"answer_idx":0,"explanation":"...","cites":[أرقام]}. '
              f"{quiz_type_text(c.state.get('qtype', 'mcq'))}\n{untrusted.wrap('lecture_segments', body)}")
    res = c.llm("generate_quiz", "question", 1, est, lambda: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
    q = parse_quiz(res.text, ctx_segs, 2 if c.state.get('qtype') == 'tf' else 4)
    if q:
        _gate("\n".join([q.question, q.explanation or ""] + list(q.options)))
    return {"quiz": q.model_dump() if q else None}


@tool("verify_quiz", "Abstain unless the question and correct option share support with the cited text")
def t_verify_quiz(c: Ctx) -> dict[str, Any]:
    q = c.state.get("quiz")
    if not q:
        raise Abstain("invalid_quiz")
    by_n = {s.n: s for s in c.segs}
    cited = [by_n[n] for n in q["cites"] if n in by_n]
    # A case question is a short invented scenario by design, so its story words are not in the lecture. For that type the
    # support is judged on the correct option plus the explanation, which must restate the lecture. Other types check the question.
    claim = (q["options"][q["answer_idx"]] + " " + q.get("explanation", "")) if c.state.get("qtype") == "case" else q["question"] + " " + q["options"][q["answer_idx"]]
    ratio = support_ratio(claim, cited)
    if ratio < 0.4:  # stricter than answers: a question invented from nothing must not pass (heuristic, not proof)
        raise Abstain("no_lexical_support")
    return {"support": round(ratio, 3)}


@tool("persist_quiz", "Save the question (answer key stays server-side until answered)")
def t_persist_quiz(c: Ctx) -> dict[str, Any]:
    from ..models import QuizItem
    q = c.state["quiz"]
    assert c.lecture
    item = QuizItem(user_id=c.user.id, lecture_id=c.lecture.id, concept=c.state["concept"], question=q["question"], options=q["options"],
                    answer_idx=q["answer_idx"], explanation=q.get("explanation", ""), cites=q["cites"])
    c.db.add(item)
    c.db.flush()
    return {"quiz_item_id": item.id}


# ------------------------------------------------------------------ tools: flashcards (up to 3 cards about one concept)
MAX_AI_CARDS = 3


@tool("generate_flashcards", "One model call: up to 3 question/answer cards from the retrieved segments only", kind="llm")
def t_generate_flashcards(c: Ctx) -> dict[str, Any]:
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    by_n = {s.n: s for s in c.segs}
    ctx_segs = [by_n[n] for n in c.state["hits"]]
    body = numbered(ctx_segs)
    est = c.provider.estimate_cost(estimate_tokens(body) + PROMPT_OVERHEAD, 600)
    system, _ = policy_for(c.profile)
    prompt = (f"{untrusted.wrap('concept', c.state['concept'], limit=400)}\n"
              'اعمل لحد 3 بطاقات مراجعة (سؤال وإجابة قصيرة) من المقاطع دي بس. JSON فقط: {"cards":[{"front":"...","back":"...","cite":رقم}]}. '
              f"الإجابة لازم تكون من نص المقاطع.\n{untrusted.wrap('lecture_segments', body)}")
    res = c.llm("generate_flashcards", "question", 1, est, lambda: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
    cards = parse_cards(res.text, ctx_segs)
    for card in cards:
        _gate(card["front"] + "\n" + card["back"])
    return {"cards": cards}


@tool("verify_flashcards", "Keep only cards whose answer shares support with the cited text; abstain when none are left")
def t_verify_flashcards(c: Ctx) -> dict[str, Any]:
    by_n = {s.n: s for s in c.segs}
    kept, best = [], 0.0
    for card in c.state.get("cards") or []:
        seg = by_n.get(card["cite"])
        ratio = support_ratio(card["front"] + " " + card["back"], [seg]) if seg else 0.0
        if ratio >= 0.4:
            kept.append(card); best = max(best, ratio)
    if not kept:
        raise Abstain("no_lexical_support")
    c.state["cards"] = kept
    return {"kept": len(kept), "support": round(best, 3)}


@tool("persist_flashcards", "Save the verified cards for this student (skips a card with the same question)")
def t_persist_flashcards(c: Ctx) -> dict[str, Any]:
    from ..models import Flashcard
    assert c.lecture
    have = {x for x in c.db.scalars(select(Flashcard.front).where(Flashcard.user_id == c.user.id, Flashcard.lecture_id == c.lecture.id))}
    n = 0
    for card in c.state["cards"]:
        if card["front"] in have:
            continue
        c.db.add(Flashcard(user_id=c.user.id, lecture_id=c.lecture.id, front=card["front"], back=card["back"], source="ai")); n += 1
    c.db.flush()
    return {"saved": n}


# ---- cards for the lecture itself, with no concept typed (auto)
@tool("retrieve_coverage", "Pick up to three windows spread across the lecture (no model call)")
def t_retrieve_coverage(c: Ctx) -> dict[str, Any]:
    """Cards asked for without a concept cover the lecture, so retrieval has to be spread over the whole thing: one
    window would turn a long lecture into cards about its first page. Three windows, three segments each, taken evenly
    from start to end; a short lecture is a single window."""
    if not c.lecture or c.lecture.user_id != c.user.id or not c.lecture.transcript:
        raise StepFailed("lecture_not_found")
    segs = list(c.segs)
    if not segs:
        raise Abstain("nothing_retrieved")
    per = 3
    windows: list[list[int]] = []
    if len(segs) <= per:
        windows = [[x.n for x in segs]]
    else:
        spans = min(3, max(1, len(segs) // per))
        size = len(segs) / spans
        for i in range(spans):
            chunk = segs[int(i * size):int((i + 1) * size)] or segs[int(i * size):int(i * size) + per]
            if not chunk:
                continue
            step = max(1, len(chunk) // per)
            windows.append([x.n for x in chunk[::step][:per]])
    windows = [w for w in windows if w]
    if not windows:
        raise Abstain("nothing_retrieved")
    c.state["windows"] = windows
    c.state["anchor"], c.state["anchor_kind"] = (c.lecture.title or "المحاضرة"), "lecture"
    return {"windows": windows, "anchor": c.state["anchor"], "anchor_kind": "lecture"}


@tool("generate_flashcards_auto", "One model call per window: up to 3 cards from that window's segments only", kind="llm")
def t_generate_flashcards_auto(c: Ctx) -> dict[str, Any]:
    if c.provider is None:
        raise StepFailed("ai_not_connected")
    by_n = {x.n: x for x in c.segs}
    system, _ = policy_for(c.profile)
    cards: list[dict[str, Any]] = []
    for wi, win in enumerate(c.state.get("windows") or [], start=1):
        ctx_segs = [by_n[n] for n in win if n in by_n]
        if not ctx_segs:
            continue
        body = numbered(ctx_segs)
        est = c.provider.estimate_cost(estimate_tokens(body) + PROMPT_OVERHEAD, 600)
        prompt = (f"{untrusted.wrap('lecture_part', str(wi), limit=20)}\n"
                  'اعمل لحد 3 بطاقات مراجعة (سؤال وإجابة قصيرة) من المقاطع دي بس، وكل بطاقة تحط رقم المقطع اللي جاية منه. '
                  'غطّي الأفكار المهمة في المقاطع، ومتكررش نفس السؤال. '
                  'JSON فقط: {"cards":[{"front":"...","back":"...","cite":رقم}]}.\n'
                  f"{untrusted.wrap('lecture_segments', body)}")
        # The ledger key includes the step name: one key per window, or the second call reads as a duplicate.
        res = c.llm(f"generate_flashcards_auto:{wi}", "question", 1, est,
                    lambda est=est, prompt=prompt, system=system: c.provider.generate(system, prompt, json_mode=True))  # type: ignore[union-attr]
        for card in parse_cards(res.text, ctx_segs):
            _gate(card["front"] + "\n" + card["back"])
            cards.append(card)
    if not cards:
        raise Abstain("no_cards")
    c.state["cards"] = cards
    return {"cards_made": len(cards)}   # not "cards"/"windows": those are the state keys this step reads


# Image generation is registered so the capability is visible and auditable, but it is refused:
# the free path draws the content map from labels with our own code, and a paid image API needs an
# explicit admin decision and key. See docs/ARCHITECTURE.md.
@tool("generate_image", "Paid image generation (not available in this build)", kind="disabled",
      disabled_reason="Paid image generation is off. Free path: content map drawn from validated labels.")
def t_generate_image(c: Ctx) -> dict[str, Any]:  # pragma: no cover - never executed
    raise StepFailed("tool_disabled")


# ------------------------------------------------------------------ planner
PLANS: dict[str, list[str]] = {
    "study_pack": ["load_lecture", "segment", "cache_lookup", "require_provider", "estimate_cost", "approval_gate",
                   "generate_pack", "verify_pack", "repair_pack", "persist_pack"],
    "answer": ["retrieve_segments", "generate_answer", "verify_answer", "verify_cross_language", "persist_answer"],
    "external": ["generate_external", "persist_external"],
    "web": ["web_search", "generate_web", "persist_web"],
    "quiz": ["retrieve_concept", "generate_quiz", "verify_quiz", "persist_quiz"],
    "flashcards": ["retrieve_concept", "generate_flashcards", "verify_flashcards", "persist_flashcards"],
    # the same cards without a concept typed: cover the lecture, window by window, and keep the grounded cards
    "flashcards_auto": ["retrieve_coverage", "generate_flashcards_auto", "verify_flashcards", "persist_flashcards"],
    # medical answers grounded per sentence in the student's content and the approved library (orchestration/sourced.py)
    "answer_sourced": ["retrieve_sourced", "generate_sourced", "verify_sourced", "persist_sourced"],
    "simplify_sourced": ["load_simplify_refs", "generate_simplify", "verify_simplify", "persist_simplify"],
}


def plan_for(goal: str) -> list[str]:
    if goal not in PLANS:
        raise ValueError("unknown goal")
    return PLANS[goal]


# ------------------------------------------------------------------ runner
ANSWER_GOALS = ("answer", "answer_sourced", "web")
# Codes that mean the platform failed, not that the answer pipeline said no: a wallet, a network, a missing key. They are
# counted apart, because they are not a quality signal (the owner's number is success / (runs - infrastructure failures)).
INFRA_CODES = frozenset({"provider_error", "insufficient_credit", "ai_not_connected", "llm_call_limit", "duplicate_in_flight",
                           "semantic_unavailable"})


def _note_answer_outcome(db: Session, run: AgentRun, status: str, error: str | None, retries: int = 0) -> None:
    """One row per answered question, written at the only place every run passes through.

    The admin screen computes the success rate from these rows and nothing else, so the number the owner is shown and the
    number a measurement produces cannot drift apart: ok = answered, abstain = refused with a reason, infra = the platform
    failed, failed = the pipeline broke. A metric must never break an answer, so nothing here is allowed to raise.
    """
    if run.goal not in ANSWER_GOALS:
        return
    if status == "done":
        outcome, reason = "ok", ""
    elif status == "abstained":
        outcome, reason = "abstain", (error or "")
    elif status == "failed":
        outcome, reason = ("infra" if (error or "") in INFRA_CODES else "failed"), (error or "")
    else:
        return
    detail = {"outcome": outcome, "reason": reason, "retries": int(retries or 0), "goal": run.goal, "run_id": run.id}
    if (getattr(run, "state", None) or {}).get("judge_unconfirmed"):
        # The cross-language judge could not confirm this answer but did not contradict it, so it was kept. Marked apart
        # from a clean success so the admin's numbers can say how many answers arrive this way, and how many are wrong.
        detail["unconfirmed"] = True
    try:
        db.add(AuditLog(actor_id=run.user_id, action="answer_outcome", detail=detail))
        db.flush()
    except Exception:  # noqa: BLE001 - a metric must never break an answer
        pass


def _finish(db: Session, run: AgentRun, status: str, error: str | None = None, retries: int = 0) -> AgentRun:
    run.status, run.error = status, error
    run.finished_at = datetime.now(timezone.utc) if status != "awaiting_approval" else None
    _note_answer_outcome(db, run, status, error, retries)
    db.commit()
    return run


def run_goal(db: Session, provider: AiProvider | None, user: User, goal: str, idem_key: str,
             lecture_id: int | None = None, args: dict[str, Any] | None = None,
             sleep: Callable[[float], None] = time.sleep) -> AgentRun:
    plan = plan_for(goal)
    run = db.scalar(select(AgentRun).where(AgentRun.idem_key == idem_key))
    if run and run.status in ("done", "abstained"):
        return run  # idempotent: the same request returns the stored result
    if not run:
        run = AgentRun(user_id=user.id, goal=goal, lecture_id=lecture_id, idem_key=idem_key, state={"args": args or {}, "attempt": 1})
        db.add(run)
        db.commit()
    else:
        db.refresh(run)  # an admin approval may have been written by another session
        run.state = {**run.state, "attempt": int(run.state.get("attempt", 1)) + 1}
        run.status, run.error = "running", None
        db.commit()
    lecture = db.get(Lecture, lecture_id) if lecture_id else None
    state: dict[str, Any] = dict(run.state.get("args", {}))
    state["attempt"] = run.state.get("attempt", 1)
    from ..learning import lang as lang_mod
    # The model never chooses the explanation language: pin it once per run from the student's own words (or, for a
    # whole-lecture summary, the lecture itself), so the same Arabic question cannot answer in Arabic one time and in
    # English the next. An explicit pick from the student still wins.
    state["lang"] = lang_mod.resolve(state.get("lang"), state.get("question", ""),
                                     lecture.transcript if lecture and lecture.transcript else "", state.get("intent", ""))
    ctx = Ctx(db, provider, user, run, lecture, args or {}, state, sleep=sleep)
    if lecture and lecture.transcript:
        ctx.segs = segment_transcript(lecture.transcript)
    if goal == "answer" and lecture and state.get("extra_lectures"):
        # question over several of the student's OWN lectures: one numbered list, and a map back to (lecture, local number)
        ctx.segs, ctx.seg_map = [], {}
        for lid in [lecture.id, *state["extra_lectures"]]:
            lec_i = db.get(Lecture, lid)
            if not lec_i or lec_i.user_id != user.id or not lec_i.transcript:
                continue
            for sg in segment_transcript(lec_i.transcript):
                g = len(ctx.segs) + 1
                ctx.segs.append(Segment(g, sg.text))
                ctx.seg_map[g] = {"lecture_id": lec_i.id, "n": sg.n, "title": (lec_i.title or "")[:80]}
    done = {s.idx: s for s in db.scalars(select(AgentStep).where(AgentStep.run_id == run.id, AgentStep.status.in_(("ok", "skipped"))))}
    max_steps = int(get_num(db, "max_steps_per_run"))

    for idx, name in enumerate(plan):
        if idx >= max_steps:
            return _finish(db, run, "failed", "step_limit")
        prior = done.get(idx)
        if prior:
            state.update({k: v for k, v in prior.output.items() if not k.startswith("_")})
            continue
        tl = REGISTRY[name]
        if tl.kind == "disabled":
            return _finish(db, run, "failed", "tool_disabled")
        started = time.monotonic()
        ctx.step_cost = 0.0
        try:
            out = tl.fn(ctx)
            try:
                validate_output(name, out)
            except ValueError:
                raise StepFailed("bad_step_output")  # a tool returned keys or types it did not declare: stop, do not carry it forward
            status = "skipped" if "_skip" in out else "ok"
            _save_step(db, run, idx, name, status, out, ctx.step_cost, started, None)
            state.update({k: v for k, v in out.items() if not k.startswith("_")})
        except PauseForApproval:
            _save_step(db, run, idx, name, "paused", {}, 0.0, started, None)
            if lecture:
                lecture.status = "awaiting_approval"
            return _finish(db, run, "awaiting_approval")
        except Abstain as a:
            _save_step(db, run, idx, name, "failed", {"abstain": a.reason}, ctx.step_cost, started, a.reason)
            return _finish_abstain(db, run, user, lecture, state, a)
        except StepFailed as e:
            db.rollback()
            _save_step(db, run, idx, name, "failed", {}, ctx.step_cost, started, e.code)
            if lecture and goal == "study_pack":
                lecture.status = "needs_ai" if e.code == "ai_not_connected" else "failed"
                lecture.error = e.code
                if e.code == "lecture_too_long":
                    # The content was refused for size, so it is not kept and not charged: the same rule a duplicate
                    # upload follows. Without this the student paid quota for a lecture they never got.
                    lecture.transcript, lecture.md_bytes = "", 0
                    lecture.pack, lecture.pack_bytes = None, 0
            return _finish(db, run, "failed", e.code)
        db.commit()
    return _finish(db, run, "done", retries=state.get("answer_retries", 0))


def _save_step(db: Session, run: AgentRun, idx: int, tool_name: str, status: str, out: dict[str, Any], cost: float,
               started: float, error: str | None) -> None:
    safe = {k: v for k, v in out.items() if k != "_skip"}
    if "_skip" in out:
        safe["_skip"] = out["_skip"]
    row = db.scalar(select(AgentStep).where(AgentStep.run_id == run.id, AgentStep.idx == idx))
    if not row:
        row = AgentStep(run_id=run.id, idx=idx, tool=tool_name, status=status)
        db.add(row)
    row.status, row.output, row.cost_usd, row.error = status, safe, cost, error
    row.duration_ms = int((time.monotonic() - started) * 1000)
    db.flush()


def _finish_abstain(db: Session, run: AgentRun, user: User, lecture: Lecture | None, state: dict[str, Any], a: Abstain) -> AgentRun:
    if run.goal in ("quiz", "flashcards") and lecture:
        from ..models import LedgerEntry
        for e in db.scalars(select(LedgerEntry).where(LedgerEntry.run_id == run.id, LedgerEntry.kind == "question")):
            e.status = "released"  # an abstained quiz is not charged to the student's question count
    if run.goal in ("answer", "web", "answer_sourced") and lecture:
        # The model may have been called and its reservation settled; an abstained answer is not charged
        # to the student's trial question count.
        from ..models import LedgerEntry
        for e in db.scalars(select(LedgerEntry).where(LedgerEntry.run_id == run.id, LedgerEntry.kind == "question")):
            e.status = "released"
        from ..knowledge.grounding import NO_SUPPORT_TEXT
        text = WEB_ABSTAIN if run.goal == "web" else (NO_SUPPORT_TEXT if run.goal == "answer_sourced" else ABSTAIN_TEXT)
        if a.reason == "semantic_unavailable":
            text = TECH_ABSTAIN_TEXT      # technical, not "the answer is not in this lecture"
        db.add(ChatMessage(lecture_id=lecture.id, user_id=user.id, role="user", content=state.get("question", "")))
        db.add(ChatMessage(lecture_id=lecture.id, user_id=user.id, role="assistant", content=text, abstained=True, source="web" if run.goal == "web" else "lecture"))
    return _finish(db, run, "abstained", a.reason, retries=state.get("answer_retries", 0))


from . import sourced  # noqa: E402,F401  (registers the medical-knowledge tools used by the answer_sourced plan)
from . import simplify_more  # noqa: E402,F401  (registers the «بسّطها أكتر» tools used by the simplify_sourced plan)
