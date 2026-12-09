# The AI router: lanes, difficulty, racing, and the numbers

**Status: built on `feat/ai-router`, tested with mocked providers only. No real vendor call was made and no
production database was touched.** Migration `0037` is additive and has not been applied anywhere.

## Why it exists

The platform used to reach a model through a fixed chain: the route's provider, then the primary, then the
fallbacks in priority order. That answers "which key when one breaks". It does not answer the owner's actual
questions: which key should serve *this* kind of work, how do we keep a student from ever feeling the switching,
and where do the tokens actually go. The router is that answer.

## How a request is routed

1. **Lane** (`app/orchestration/lanes.py`). The family of work, and therefore its traffic:

   | lane | tasks | raced? | notes |
   |---|---|---|---|
   | `answer` | `qa`, `explain` | yes | a student is looking at the screen |
   | `content` | `summary`, `concept_map` | no | bulk material, nobody waits on one call |
   | `drill` | `quiz`, `flashcards` | no | many small calls |
   | `video` | `video` | no | heavy by nature |
   | `admin` | `admin` | no | the platform's own tasks |

   A task name the router does not know is treated as `answer`: that is the lane with the most fallbacks, and
   dropping a request there would be the visible failure.

2. **Difficulty** (`light` / `standard` / `heavy`). From the task (`video` is heavy by nature) and from the size
   of the prompt (`ai_router_light_chars` = 2500, `ai_router_heavy_chars` = 12000). The caller can override it.
   Heavy work is **escalated** to the paid tier when the key that would lead is on the free or local one: that is
   the case where a cheap model starts inventing facts. Light work is never pulled off the admin's chosen key;
   difficulty then only orders the rest of the chain.

3. **Order** (`app/orchestration/router.py`). A route the admin pinned for a task leads, always. Otherwise the
   admin's primary leads, and everyone after it is ordered by a score from `app/orchestration/health.py`:
   success rate, EWMA latency (1.0 at 0 ms, 0.5 at 2 s), consecutive failures, requests currently in flight,
   remaining daily quota, the admin's weight, and a bonus for the tier this difficulty asks for. Keys that are
   cooling down or over a daily limit go last rather than being removed: when everything else fails, trying the
   cooled key beats telling the student nothing.

4. **Race**. For `answer`-lane work, if the leading key has not answered within `ai_router_race_ms` (default
   4000 ms), a second healthy key starts the same prompt in parallel and the first good answer is returned. The
   losing call still finishes and is still counted: it really spent tokens. `ai_router_race_ms = 0` switches the
   race off without touching anything else.

5. **Failover**. `429` cools the key for 15 minutes, `401/403` for 30 minutes (a rejected key does not fix
   itself). A transport error or a `5xx` is retried once on the same key before moving on. When every key fails,
   one `all_providers_failed:<task>` row goes to the admin's problem log, and the caller gets a single provider
   error, which the existing API layer already turns into the calm "try again in a bit" message.

6. **Parallelism**. `Router.parallel(items, fn)` runs independent work at most `ai_router_max_parallel` (default
   4) at a time and returns results in input order. Workers inside a map never start their own race: the
   parallelism is already there.

## What is counted

One row per **attempt** in `ai_call_log`, races and retries included: provider name and id, model, lane,
difficulty, `tokens_in`, `tokens_out`, `tokens` (the total, for the older screens), `cost_usd` at that provider's
own price, latency, success, error class (never the prompt), attempt number, `raced`, and `user_id` when the
request belongs to an account. `usage_ledger` keeps doing what it did: per-student budget reservations.

## Admin surface

- `GET /api/admin/ai/router` — router settings; the lanes; per **key** (requests, tokens in/out, cost, average
  and worst latency, error rate, raced calls, live health, limits, status); per **account** (requests, tokens,
  cost today, its limits, whether it is blocked); race counters; the last 25 attempts.
- `PUT /api/admin/ai/router/settings` — `enabled`, `race_ms`, `retry_transient`, `max_parallel`, `light_chars`,
  `heavy_chars`. Audited; refuses `light_chars > heavy_chars`.
- `GET /api/admin/ai/router/plan?task=qa&difficulty=heavy` — the order that task would use right now with the
  score behind each place. Read-only, makes no AI call.

`ai_router_enabled = 0` returns the previous plain priority chain (`registry.FallbackProvider`), unchanged, for
one release of safety.

## OpenRouter (one key, many vendors)

`OPENROUTER_API_KEY` in the environment is the only place this key lives: not in the database, not in a log line, not
in an error string. With the key set and `ai_openrouter_enabled = 1`, `registry.build_openrouter` builds the provider
and it joins the router's candidates next to the admin's own keys, so Cloudflare keeps working and the router can lead
with OpenRouter, escalate heavy work to it, or fail over to it when a free-tier key runs out. Nothing is written to the
database: switching this on is an environment change.

- `ai_openrouter_models` is the model list, and its order is the fallback order. The default is
  `openai/gpt-oss-120b, google/gemini-2.5-flash-lite, deepseek/deepseek-v4-flash`, priced from
  https://openrouter.ai/api/v1/models (read 2026-12-08) at $0.09/$0.36, $0.10/$0.40 and $0.09/$0.18 per 1M tokens.
- The model changes only when the model itself is the problem: 404 (unknown model), 400 (this model cannot serve the
  request) or a cut-off answer. A 429, a 5xx or a dropped connection is raised as transient, so the router retries the
  same model or fails over on its own terms. 401/403 stop the whole provider: that is the key, not the model.
- An admin row of kind `openrouter` works too: the row then carries priority, weight and daily limits, while the key
  still comes from the environment. The admin panel offers the kind and leaves the key field empty for it.
- No real OpenRouter call has been made from this repo yet: every test uses a mocked transport.

## What is not done

- **The admin panel is covered by component tests and a production build, not by a screenshot.** The section in
  `web/src/app/pages/ai-admin.ts` (`#router`) renders the per-key and per-account numbers and writes the three
  knobs; two vitest cases assert the rendered values and the saved `race_ms`. Nobody has looked at it in a browser
  yet, and it has not been seen against a real `/api/admin/ai/router` response.
- The race is not measured on a real vendor: unit tests use a mocked transport with a deliberate 1.5 s delay. On
  that setup a 1500 ms slow key becomes a 350 ms answer with `race_ms = 300`, and the losing call is still counted.
- Nothing here decides *quality*: a key that answers fast and wrong still wins a race. The grounding gate and the
  answer checks stay the place where wrong answers are caught.

## المسار المختلط: سؤال بلغة والمحاضرة بلغة تانية

قياس حقيقي على Cloudflare Workers AI (`@cf/openai/gpt-oss-120b`)، ٢٠٢٦-١٢-٠٩. العيّنة: ٢٠ سؤال طبي، ١٠ عربي على محاضرة
إنجليزي و١٠ إنجليزي على محاضرة عربي، كل سؤال ٣ نداءات (~٤٠ ثانية و~١٧٥ neuron لوحده، و٤ في نفس الوقت = ٦-٧ ثواني للسؤال).

### نداء «حوّل السؤال لمصطلحات» متشالش

| طريقة البحث | الفقرة الصح اتجابت |
| --- | --- |
| بالمصطلحات المحوّلة من الموديل | ١٧ / ٢٠ |
| بالسؤال زي ما هو | ٣ / ٢٠ (و١٧ مرة البحث رجع فاضي خالص) |

البحث بيطابق كلمات، والسؤال العربي على محاضرة إنجليزية مالوش أي كلمة مشتركة معاها. النداء بيكلّف ٨-٢٠ ثانية، وده تمن
إن الاسترجاع يشتغل أصلًا. اللي يشيله لازم يعرف إنه بيرجّع البحث لصفر.

### الحاكم (cross-language judge)

- قبل التعديل: ١٦ من ٢٠ اتردّ عليهم، ٤ امتنعوا. مراجعة ردود الموديل: **٣ من ٣ رفض للحاكم كان غلط** (إجابة صحيحة
  ومستشهدة بالفقرة الصح، والحاكم رجّع `supported:false, contradicted:false`)، والامتناع الوحيد الصح كان بوابة الأرقام
  (إجابة اخترعت «٢٤ ساعة» مش في المحاضرة).
- السياسة من ٢٠٢٦-١٢-٠٩: **الامتناع بس مع `contradicted: true`**. «مش متأكد» → الإجابة بتوصل للطالب، وبتتسجل في
  `answer_outcome` بعلامة `unconfirmed`، وبتظهر في `GET /api/admin/ai/router/answers` كـ`unconfirmed` و`unconfirmed_pct`.
  الرد اللي مفيهوش حكم سليم (كلام، أو `"true"` كنص، أو مفتاح ناقص) لسه بيفشل مقفول.
- **بوابة الأرقام** (`xcheck.unanchored(terms=False)`) شغالة دايمًا قبل الحاكم ومش بتتأثر بالسياسة دي.
- بعد التعديل، على نفس العيّنة: **١٨ من ٢٠ اتردّ عليهم (امتناع ١٠٪)، و٠ من ١٨ إجابة غلط**. الامتناعين: واحد اخترع رقم
  (بوابة الأرقام)، وواحد الموديل نفسه قال `supported:false` في كائن الإجابة.

## حد معروف: الحصة المجانية بتخلص ومفيش بديل مدفوع

- الحصة: Cloudflare Workers AI، **١٠٠٠٠ neuron في اليوم**، بترجع ٠٠:٠٠ UTC (٢ بالليل بتوقيت القاهرة في الشتا، ٣ في الصيف).
  المصدر: https://developers.cloudflare.com/workers-ai/platform/pricing/
- الاستهلاك المقاس (٢٠٢٦-١٢-٠٩، `@cf/openai/gpt-oss-120b`): **~٥٦ neuron للسؤال** اللي سؤاله ومحاضره بنفس اللغة،
  و**~١٧٥ neuron** للسؤال المختلط (٣ نداءات). أسعار الموديل: ٣١٨١٨ neuron لكل مليون توكن دخل و٦٨١٨٢ لكل مليون خرج.
- يعني الحصة اليومية = **~١٧٩ سؤال في اليوم لكل الطلبة مجتمعين** (لو كل الأسئلة بنفس اللغة)، أو **~٥٧ سؤال** لو كلها مختلطة.
  محاضرة واحدة + ٢٠ سؤال ≈ ٢١٠٠ neuron → **~٤-٥ طلبة في اليوم** (ده تقدير للتحويل، مش مقاس).
- الرصيد المدفوع **صفر** ومفيش مفتاح مدفوع مسجّل، فمفيش بديل: لما الحصة تخلص، الطالب بياخد رسالة عربية واضحة
  «الحد المجاني للذكاء الاصطناعي خلص النهاردة. هيرجع يشتغل تلقائيًا بعد ٢ بالليل تقريبًا، جرّب تاني بعد كده.»
  (HTTP 422، مش 500)، والأدمن بياخد صف `ai_quota_exhausted` في سجل المشاكل، والمفتاح بيتقفل لحد ما المزوّد يرجع.
- مقبول مؤقتًا ومسجّل هنا كحد معروف. أي زيادة في عدد الطلبة لازم معاها مفتاح مدفوع أو حصة أكبر.

## OpenRouter is closed by default (2026-12-09)

`ai_openrouter_enabled` now defaults to `0`. OpenRouter is the one provider wired here that can spend real credit
(a paid key in `OPENROUTER_API_KEY`, or a `:free` model that stops being free), so both paths that could reach it -
`registry.build_openrouter` and the env-key fallback in `get_provider()` - refuse unless an admin writes `1`.
A missing setting or a failed read counts as closed. Turning it on is a deliberate admin write, not a default.

## Money paths closed by default (2026-12-09)

Four changes after an audit of every path that can spend:

1. **`ai_provider` defaults to `cloudflare`** (the free tier). Any other provider is an explicit admin choice.
2. **A money cap of `0` means "no paid spending", not "no cap".** A call whose estimate is zero (the free tier) still
   passes; a call that would cost money does not. `Router.estimate_cost` returns 0 when the leading candidate is free,
   so the free tier is never blocked by a 0 cap. Defaults stay `daily_global_budget_usd=2.0`,
   `user_daily_budget_usd=0.10`; a missing or unreadable setting reads as `0` (the narrowest reading).
3. **Illustrations are booked like any model call**: `/api/admin/library/ai-image` reserves a ledger entry before the
   network call, releases it on failure and settles at zero money on success. They draw on the same Workers AI free
   allowance as the students' questions, so they now show up in the day's usage instead of quietly eating it.
4. **`ai_openrouter_enabled` defaults to `0`** - see the section above.

Known gap, not fixed: the race (`ai_router_race_ms`) and the transient retry can make two calls for one question. Both
are real calls, but the ledger records the one that served, so the *reported* cost of a paid key can be lower than what
the vendor billed. It is under-reporting, not extra spending. Left as is on 2026-12-09.

## Distribution: no primary, no fallback (2026-12-09, off by default)

`ai_distribution=1` replaces the ordered chain with a smooth weighted round-robin over every routeable key. Closed by
default; the admin opens it.

- **Share** = `weight x quality x live health`, where `weight` is the admin's, `quality` is the measured coefficient from
  the five acceptance cases, and the health score (already in `health.Board`) lets a key that keeps failing lose share
  on its own. Smooth WRR is deterministic on purpose: a test counts the exact split (5/3/2, 8/4), which a random pick
  could not prove.
- **Never routed to**: `quality = 0` (leaks an answer, invents a number, answers in the wrong language), a paid key with
  no ceiling of its own (`daily_usd = 0`), a key that spent today's `daily_usd`, a key over its request/token cap, a key
  in cooldown.
- **Money**: per-row `daily_usd` (migration 0041) + `daily_global_budget_usd` + the new `monthly_global_budget_usd`
  (ships at `0` = no paid spending at all). All three are checked before the network call.
- **Live adaptation**: `quality` is a prior, not a verdict. The health score moves the share on production traffic.
- Not in this change: the admin page, and recording a wrong-language answer as a health failure (that hook goes in the
  answer step, next).

## Known bug: retrieval misses the answer in a long lecture (todo-01M9DZKCM47YSCP8XX1HCH0W4R)

Measured 2026-12-09 on a 150-segment English lecture with the answer in segment 75 and an Arabic question:
`gpt-oss-120b` ended in `nothing_retrieved` (abstained on a question whose answer was there), while `gpt-oss-20b`
answered correctly in 10.2 s. The rewrite call produced search terms that matched no segment. This is a retrieval bug,
not a model-quality one, so it does not change any weight; it is tracked in the todo above.
