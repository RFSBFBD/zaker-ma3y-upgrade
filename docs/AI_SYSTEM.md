# AI study system

What the AI path actually is in this repository, what limits it, and where its quality is unproven. Written from
`backend/app/orchestration/` (3,477 lines), `backend/app/learning/`, `backend/app/knowledge/` and
`backend/app/core/untrusted.py`, on 2026-12-09. Where a claim rests on a test, the test file is named. Where it rests on
nothing but my reading, it says so.

**No model call in this document was made against a real provider.** No key exists in this environment. Every automated
AI assertion in the suite runs against `FakeProvider` in `tests/conftest.py`, a scripted stub the app never imports.

## The path a request takes

```
student request
  -> access + quota + budget gate          budget.py, access/service.py
  -> context resolution                    lectures.transcript, segments, chat history
  -> intent / task                         learning/intent.py, learning/modes.py
  -> plan chosen by plain code             orchestration/agent.py  (no model decides this)
  -> tools, each with a kind               orchestration/registry.py
  -> knowledge retrieval when needed       knowledge/retrieve.py, orchestration/study.py
  -> AI router picks the key               orchestration/router.py
  -> provider call                         orchestration/provider.py (the only module that leaves the process)
  -> output validation + grounding gate    state_schema.py, core/untrusted.py, study.py:support_ratio
  -> answer, or abstain                    agent.py:ABSTAIN_TEXT
  -> evidence recorded                     agent_runs / agent_steps / ai_call_log / usage_ledger
```

The single most important design decision, and the reason prompt injection cannot pick a tool: **the plan is chosen by
code from the goal and the student's profile.** Models are used only inside tools that need language ability. Content
can never select a tool, run one, spend budget, or reach another student's data.

## The agent (`orchestration/agent.py`, 820 lines)

Its own docstring lists the rules, and each one is enforced in code and covered by a test:

| Rule | How it is enforced |
| --- | --- |
| Deterministic plan | `study_pack` and `answer` plans are functions of the goal, not of a model reply |
| Tool kinds | `local` (free), `llm` (budgeted), `disabled` (refused). Image generation is a disabled tool |
| Hard limits per run | `max_steps_per_run` (12), `max_llm_calls_per_run` (3) — both settings, editable in the admin console |
| Checkpoints | every step is a row in `agent_steps`; a resumed run skips completed steps |
| Budget first | `budget.reserve` before every model call; released if the call fails or abstains |
| One retry, one repair | a transient provider error is retried once; invalid JSON gets one repair attempt |
| Human approval gate | a run whose cost exceeds `approval_cost_threshold_usd` (default $0.25) pauses for an admin |
| Grounding or abstain | the result must pass the check; otherwise the student gets a plain "not in this lecture" line, never a guess |
| Output gate | a reply that leaks the instructions, adds a link the source lacks, or embeds remote content is refused |

`ABSTAIN_TEXT` is a real, user-visible sentence in Arabic, not an empty response.

## The budget gate (`orchestration/budget.py`)

Every model call reserves before it is made. Check and insert run in one transaction under a
`pg_advisory_xact_lock`, so two concurrent requests cannot both squeeze under a cap. An idempotency key makes a retry
return the first reservation instead of charging twice. A failed or abstained call releases its reservation.

The caps that exist (defaults from `core/config.py`): a daily budget per user and globally (both `0` = off right now), a
daily request count per student, an hourly request count per student (60), a hard daily count of every model call per
Cairo day (40), token caps, and per-feature off switches. "Too much, too fast" reasons are answered with 429, not 500.

## The router (`orchestration/router.py`, 393 lines)

Before this module a request walked a fixed chain (route provider -> primary -> fallbacks by priority). That is a
failover list, not a router. The current one, per its docstring:

1. **Lane and difficulty** (`lanes.py`, `tiers.py`): `answer` (the student is waiting, racing enabled), `content` (bulk
   study material), plus drill, video and admin lanes. Difficulty light / standard / heavy decides which tier leads.
2. **Health** (`health.py`): per-key success rate, average latency, current load.
3. **Race**: for lanes a student is waiting on, if the leading key is silent for `ai_router_race_ms` (4,000), a second
   healthy key starts the same call in parallel and the first good answer wins.
4. **Failover**: a failing key, a 429, or a rejected key is cooled down (15 minutes for quota, 30 for auth) and the next
   key takes the same prompt. A transient failure is retried once on the same key first.
5. **Accounting**: every attempt, including the losing side of a race, is written to `ai_call_log` with tokens, cost,
   lane, difficulty and latency.

The module states plainly that it never writes prompt text into logs: the error class only, never the content.

`tiers.py` carries one line that matters beyond engineering: `FREE_TIER_FOR_STUDENT_CONTENT = True`. Its own comment
says it is set by the owner's decision, not by the code. Turning it off moves bulk tasks to the paid tier and leaves the
free tier as fallback only. **With the current value, student content can reach a free tier whose provider may use it to
improve its products** — which is why `docs/ARCHITECTURE.md` and the README forbid real student data on the free tier.

## The knowledge layer (`knowledge/`, `orchestration/sourced.py`)

Medical answers may only come from the student's own content plus an approved, licensed, credited reference library.
Sources start as drafts and are only quotable after an admin publishes them; NC/ND licences are refused
(`knowledge/licences.py`, `test_knowledge_seed.py`). Every sentence carries the reference it came from, and
`orchestration/sourced.py` removes a sentence with no reference, with a figure its reference does not contain, or with
almost none of its words in its reference. If too little survives, the answer abstains.

## The grounding gate, and exactly how weak it is

The only automatic check on a summary, an answer or a quiz question is **lexical**: the share of the claim's words that
also appear in the cited segments (answers >= 5%, quiz >= 40%). It catches content that shares nothing with its source.
It does **not** prove medical correctness, does **not** catch a wrong claim that reuses the source's own words, and is
**not** a measurement of the student's level. `docs/ARCHITECTURE.md` says this, and the UI says it too.

That is the honest state of quality assurance here: **a passing test says the plumbing works, not that the answer is
right.** Nothing in this repository measures answer accuracy.

## Educational capabilities, by evidence

| Capability | Status | Evidence |
| --- | --- | --- |
| Lecture summarisation and explanation with citations | Implemented, tested against the stub | `test_agent.py`, `test_api.py`; real-model quality **unverified** |
| Q&A over a lecture, with abstain | Implemented, tested | `test_chats.py`, `test_qa_review.py` |
| Quiz generation and adaptive difficulty | Implemented, tested | `test_ai_flashcards.py`, `test_adaptive.py` |
| Flashcards with FSRS scheduling | Implemented, tested | `test_flashcards` coverage in the suite, migration 0032 |
| Concept map | Implemented, drawn by our own code from validated labels (never HTML/SVG from a model) | `test_concepts.py` |
| Weakness detection / study recommendations | Partial: built from quiz results and mastery rows, self-reported progress is self-assessment | `learning/mastery.py`, `learning/adaptive.py` |
| Lecture comparison, source-grounded answers | Partial: retrieval exists; a comparison flow is not a first-class feature | my reading of `study.py` |
| Arabic / English medical terminology handling | Implemented as prompt policy and a language judge (`learning/lang.py`, `learning/xcheck.py`) | tests pass; real-model behaviour unverified |

## What is missing (against the brief)

1. **A real evaluation set.** `backend/eval/o2` and `o5` are offline scripts with a small corpus and questions. There is
   no scored dataset with accuracy, groundedness, citation correctness, hallucination rate, latency and token numbers,
   and no run of one. Roadmap D2.
2. **Any real-provider run recorded.** Roadmap D3, blocked on a key.
3. **A context-selection budget.** The code selects lecture segments and recent chat, but there is no measured
   "tokens saved" story, so the claim that unnecessary context is avoided is unproven.
4. **A per-student learning-state model that the system can be trusted to reason about.** Mastery rows exist; using them
   to change teaching behaviour is partial.
5. **Cost visibility per student in the UI.** The ledger has it; a student-facing view does not.

## How to run it with a key

```bash
export MSP_AI_PROVIDER=gemini        # or cloudflare, or openrouter via OPENROUTER_API_KEY
export MSP_GEMINI_API_KEY=...
export MSP_AI_TIER=paid              # free tier means the provider may train on the content
cd backend && python -m pytest -q tests/test_ai_router.py tests/test_failover.py
```

Then one real lecture end to end, reading `agent_runs`, `agent_steps` and `ai_call_log` to see what actually happened.
Until that has been done once and written down, every statement about answer quality in this project is an intention.
