# Implementation Status — Zaker Ma3y

As of 2026-12-09, commit `2c619d0` on `main`, audit branch `audit/engineering-pass`.
Companion documents: `docs/ENGINEERING_AUDIT.md` (what is wrong and why), `docs/ROADMAP.md` (what happens next, in order).

Status values: **VERIFIED** (proved by a run in this repo) / **PARTIALLY IMPLEMENTED** / **NOT IMPLEMENTED** /
**BLOCKED** (needs a secret, a permission or a decision from محمد) / **NOT VERIFIED** (exists, no evidence).

## Acceptance criteria from the brief

| # | Criterion | Status | Evidence or gap |
| --- | --- | --- | --- |
| 1 | Backend starts successfully | **VERIFIED** | App factory imports and serves under pytest (`TestClient` across 909 tests); `/api/health`, `/api/ready` implemented. Not started as a container here (no Docker) |
| 2 | Frontend builds successfully | **VERIFIED** | `npx ng build` -> `dist/web`, 13 s, 1 warning left (the `landing.ts` CSS budget, D-10) |
| 3 | Database migrations are consistent | **VERIFIED** | `tests/test_zz_alembic.py`: upgrade from empty + model drift check pass. Numbering hole 0035 recorded as D-13 |
| 4 | Core user flows work | **PARTIALLY IMPLEMENTED** | Every flow has API and component tests; there is **no end-to-end browser test** (T-01) |
| 5 | Authentication and authorisation verified | **VERIFIED** | `test_api.py`, `test_account.py`, `test_account_lock.py`, `test_security_sweep.py` (302 tests) |
| 6 | Tenant isolation tested | **VERIFIED** | `test_security_sweep.py` sweeps every route with a second account |
| 7 | Upload and storage workflows are durable | **PARTIALLY IMPLEMENTED** | Pipeline verified end to end in tests; durability on the deployment is **not** (ephemeral `/data/media`, no S3 abstraction, no backup): D-03, D-04, D-05 |
| 8 | Background workers operate correctly | **VERIFIED** | `test_queue.py`, `test_inline_jobs.py`, heartbeat prevents a double charge; wake-file path only partially verified (P-03) |
| 9 | AI workflows tested against real providers | **BLOCKED** | No provider key in this environment. Everything runs against `FakeProvider` |
| 10 | AI quality limitations documented | **VERIFIED** | `docs/ARCHITECTURE.md` ("Weak grounding checks"), README status section. A scored evaluation set does not exist yet (T-03) |
| 11 | 3D viewer lifecycle is safe | **VERIFIED in a real browser** | Textures, geometry, material, renderer and controls are disposed; a load that finishes after close is freed instead of attached; a double destroy releases once. `model-viewer.spec.ts` has 11 tests, **and the viewer was driven in headless Chromium (Playwright 159, `--use-gl=swiftshader`, WebGL 2.0 via SwiftShader) at a 390x844 phone viewport**: the kidney model loaded, a drag turned it, the wheel zoomed it, reset view worked, and three close/reopen cycles left exactly one canvas and no page errors or WebGL-context errors. Screenshots: `/downloads/viewer-shots/1-loaded.png` … `5-after-three-reopens.png`. Still not observed on a physical phone |
| 12 | Anatomy Atlas implemented and verified to documented scope | **NOT IMPLEMENTED** | Seven draft organ GLBs, no structure model, no hierarchy, no mesh mapping |
| 13 | Canvas annotations work | **VERIFIED** | `note-canvas.spec.ts` (14), `notebook.spec.ts` (19) |
| 14 | Model-anchored annotations | **NOT IMPLEMENTED** | Only a snapshot-to-sticker exists |
| 15 | Critical security findings resolved or explicitly blocked | **PARTIALLY IMPLEMENTED** | The code-level items are done and tested; S-01 is blocked on a secret, S-02/S-03 are open |
| 16 | No known critical data-loss defects remain | **PARTIALLY IMPLEMENTED** | No destructive application path found; D-03 and D-05 are real durability risks |
| 17 | Automated tests have actual execution results | **VERIFIED** | Backend 902 passed / 7 skipped / 0 failed (plus the new `test_upload_limits.py`, 2 passed); frontend **178** passed / 22 files after the viewer work; build green |
| 18 | Deployment documentation matches the real configuration | **PARTIALLY IMPLEMENTED** | `docs/PRODUCTION_STATE.md` describes the 2026-12-07 deployment honestly, including what was not checked; it is not re-verified today |
| 19 | Monitoring and recovery requirements documented | **PARTIALLY IMPLEMENTED** | RPO/RTO and a tested restore drill now exist (`docs/PRODUCTION_READINESS.md`, `scripts/restore_drill.sh`). No scheduled backup and no external monitoring yet |
| 20 | No existing core functionality silently removed | **VERIFIED for this pass** | This pass is additive so far (documents only). Any later change lists its files in the change log below |

## Phase status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Repository discovery and engineering audit | **VERIFIED** — `docs/ENGINEERING_AUDIT.md` |
| 2 | Production stabilisation (backend, database, storage, config, backup) | **PARTIALLY IMPLEMENTED** — audit done, fixes queued (ROADMAP P0/P1) |
| 3 | Frontend engineering and UX | **PARTIALLY IMPLEMENTED** — audit done, D-07/D-08/D-09/D-10 queued |
| 4 | AI study system | **PARTIALLY IMPLEMENTED** — agent runtime and router exist and are tested; live quality **BLOCKED** on a key |
| 5 | Universal 3D Anatomy Atlas | **NOT IMPLEMENTED** — architecture to be designed; assets are not available |
| 6 | Security and privacy | **PARTIALLY IMPLEMENTED** — strong code-level posture, no external test, two open items |
| 7 | Performance and scalability | **NOT VERIFIED** — no measurement harness; findings are from reading |
| 8 | Automated testing | **PARTIALLY IMPLEMENTED** — 1072 tests pass, no E2E, no real-provider test |
| 9 | CI/CD and deployment | **PARTIALLY IMPLEMENTED** — CI green by design, deploys on merge to `main` (a risk in itself), no rollback rehearsal |
| 10 | Documentation | **VERIFIED for the required set** — all twelve documents in the brief now exist (ARCHITECTURE plus eleven added in this pass: AUDIT, IMPLEMENTATION_STATUS, ROADMAP, ENVIRONMENT_VARIABLES, SECURITY_AUDIT, TESTING_GUIDE, DEPLOYMENT_GUIDE, DATABASE_SCHEMA, STORAGE_ARCHITECTURE, AI_SYSTEM, UNIVERSAL_ANATOMY_ATLAS, PRODUCTION_READINESS). Each states what is done, what is not, and what needs a permission or a resource |

## Launch constraint: the free AI allowance is a hard daily ceiling

Recorded 2026-12-10. The platform's primary provider is Cloudflare Workers AI on the Workers Free plan
(`@cf/openai/gpt-oss-120b` for text, `@cf/baai/bge-m3` for embeddings). That plan gives **10,000 Neurons per day**, and
the counters reset at **00:00 UTC** (02:00 Cairo in winter). Past that number every call fails until the reset.

- **The number and its source:** https://developers.cloudflare.com/workers-ai/platform/pricing/ - "Our free allocation
  allows anyone to use a total of 10,000 Neurons per day at no charge" and "All limits reset daily at 00:00 UTC".
  Rate limits are on https://developers.cloudflare.com/workers-ai/platform/limits/. The same facts are already recorded
  in `docs/PROVIDER_TERMS.md`.
- **Observed live, not only read:** on 2026-12-10 the Workers AI account used for the retrieval work answered
  `HTTP 429` with `you have used up your daily free allocation of 10,000 neurons` for both `@cf/openai/gpt-oss-120b`
  and `@cf/baai/bge-m3`. That is what stopped the live end-to-end run that day.
- **Measured cost per question** (2026-12-09, `@cf/openai/gpt-oss-120b`, 21 real answers recorded in `/tmp/cf_probe.jsonl`):
  **median 56.7 Neurons, range 45.3-76.7**, for a question and a lecture in the same language (one model call). A
  mixed-language question (Arabic question over an English lecture) needs three calls, **about 175 Neurons**.
- **What that means for capacity:** roughly **176 same-language questions a day, or about 57 mixed-language ones**,
  for the whole platform - not per student. This is arithmetic on the measured per-question cost, not a day of real
  traffic; processing a lecture (pack, embeddings) adds to it.
- **What happens when it runs out** (implemented in PR #31): the 429 is classified as `quota_exhausted`, the provider
  row is benched with `cooldown_reason = "quota_exhausted"` until its own reset time, the admin page shows the provider
  as «خلصت حصته» with `resets_at`, and the alert `provider_quota_exhausted` fires. The student gets
  «الحد المجاني للذكاء الاصطناعي خلص النهاردة. هيرجع يشتغل تلقائيًا بعد ٢ بالليل تقريبًا» instead of a wrong answer.
  With a single provider configured there is no fallback, so every question is refused until 00:00 UTC.


The ceiling itself is a launch decision for محمد, not something this document decides. What is recorded here is the
number, where it comes from, the measured cost of a question, and the exact behaviour when the number is reached.

### Options for the `no_backup_provider` gap (recorded, nothing done)

The admin page raises `no_backup_provider` because one provider is configured: when its daily allowance is spent,
nothing answers. Three free-of-charge API options are recorded here as candidates only. **No account was created, no
key was issued, no code was changed, and no provider was chosen.** Numbers come from the providers' own pages; where a
figure was carried over from the 2026-12-09 research rather than re-read today, it says so.

| Option | What the provider's own page says | Data handling |
| --- | --- | --- |
| Google AI Studio, Gemini Flash | A free tier exists for Gemini 3.1 Flash-Lite, 3.5 Flash-Lite and 3.6/3.8 Flash (`docs/PROVIDER_TERMS.md`, read 2026-11-25). The per-day request figure recorded on 2026-12-09 was **200 requests/day**; the rate-limits page on 2026-12-10 now defers the per-model number to AI Studio per project, so that figure was **not re-confirmed** | **Free tier only:** Google "uses the content you submit ... and any generated responses to provide, improve, and develop Google products and services and machine learning technologies", and "human reviewers may read, annotate, and process your API input and output ... Do not submit sensitive, confidential, or personal information to the Unpaid Services." Real students' lectures and exams would go to Google. Paid tier: "Google doesn't use your prompts ... or responses to improve our products" |
| Groq | Free plan; limits are a per-model RPM/RPD/TPM table (https://console.groq.com/docs/rate-limits), not one number. A 50-case evaluation fits inside them | Per its data page as recorded in `docs/PROVIDER_TERMS.md`: inference data not retained by default, up to 30 days for troubleshooting or abuse investigation |
| OpenRouter `:free` models | Read 2026-12-10 on https://openrouter.ai/docs/api-reference/limits: free variants get **20 requests/minute**, and **50 requests/day on an account that has purchased fewer than 10 credits, 1000/day once at least 10 credits have been purchased**. (The 2026-12-09 note had these two the other way round; the page is explicit.) 12 free models were listed on 2026-12-09 | OpenRouter itself does not store prompts by default, but every request goes to a third-party model provider under its own policy, and some free models' upstream providers do train on inputs. "Free" does not mean private |

Why this is not a technical decision: a free tier is exactly where a student's lecture text, and anything they paste
into a question, can be used for product improvement or read by a human reviewer. The same trade-off is already
written up for Gemini in `docs/PROVIDER_TERMS.md` ("Options (no choice made)"): free tier with an explicit in-product
disclosure, or a paid tier where the terms say content is not used for improvement. Which of the two is acceptable for
a platform holding real students' material is محمد's call.

## Change log for this pass

| Date | Change | Files |
| --- | --- | --- |
| 2026-12-09 | Engineering audit written from a real test run and code reading | `docs/ENGINEERING_AUDIT.md` |
| 2026-12-09 | This status file | `docs/IMPLEMENTATION_STATUS.md` |
| 2026-12-09 | Numbered roadmap with priorities and dependencies | `docs/ROADMAP.md` |
| 2026-12-09 | 3D viewer lifecycle fixed (texture disposal, load cancelled after close, listener removal, single release on double destroy) and made responsive (`ResizeObserver`, camera aspect, real box, no zero-size canvas) with pan / reset view / fit model. 8 new tests, 178 frontend tests green, build green | `web/src/app/pages/model-viewer.ts`, `web/src/app/pages/model-viewer.spec.ts` |
| 2026-12-09 | Upload ceiling pinned to the edge: new `EDGE_MAX_UPLOAD_MB = 100`, `max_upload_mb` default derives from it, guard test added | `backend/app/core/config.py`, `backend/tests/test_upload_limits.py` (new) |
| 2026-12-09 | Dead import removed: `RouterLink` in the shared-answers page (build warning `NG8113` gone) | `web/src/app/pages/qa.ts` |
| 2026-12-09 | `docs/ENVIRONMENT_VARIABLES.md`: every variable, required or optional, with the effect of leaving it out, and the `MSP_PROXY_SECRET` gap | `docs/ENVIRONMENT_VARIABLES.md` |
| 2026-12-09 | Visual verification of the viewer in headless Chromium via a temporary harness (removed again; `git status` clean apart from the committed files). Evidence: `/downloads/viewer-shots/` | `web/src/app/pages/__viewer-harness.ts` (added and deleted), `app.routes.ts` (reverted) |
| 2026-12-09 | **PR #18 merged to main** (merge commit `6b50e2d`, owner-approved). All four checks green on the PR, and the `build` and `deploy` jobs ran **skipped** on the PR - no publish from a pull request. `pages` deploy: success; the new front end is live | `.github/workflows/*`, PR #18 |
| 2026-12-09 | **Live verification after the deploy** (signed-in session, real browser): landing renders with no page errors, `/api/health` and `/api/ready` 200, "محاضراتي" lists a lecture, "البطاقات" shows the due cards. **The 3D viewer could not be opened live and the reason is content, not code:** `/api/library` returns `[]` because production has 0 published library items (admin library: 8 items, all `draft`, 7 with `model_url`; `/api/library/{id}/model` is 404 for a draft by design). Publishing anatomy models is the owner's content decision. No production data was written during the test | live site |
| 2026-12-09 | **P0 closed**: `MSP_PROXY_SECRET` (Render) and `PROXY_SECRET` (Pages) are set and the bridge was proven end to end; `MSP_TOMBSTONE_SECRET` verified present. Rebased onto `main` (`bba9e71`) and merged that pass's live verification into `docs/SECURITY_AUDIT.md` as section 6, keeping both versions. S-01 and S-06 are CLOSED | `docs/SECURITY_AUDIT.md`, `docs/DEPLOYMENT_GUIDE.md`, `docs/ENVIRONMENT_VARIABLES.md`, `docs/ROADMAP.md`, `docs/ENGINEERING_AUDIT.md` |
| 2026-12-09 | **Gate correction**: neither deploy workflow triggered on `pull_request`, so a branch protection rule requiring their checks would have made every PR unmergeable. Both now trigger on `pull_request` (no path filter, for the same reason) and their publish jobs are guarded with `if: github.event_name != 'pull_request'`. `render.yaml` now sets `autoDeploy: false` | `.github/workflows/pages.yml`, `.github/workflows/render-image.yml`, `render.yaml`, `docs/DEPLOYMENT_GUIDE.md` |
| 2026-12-09 | **Deploy gate**: `pages.yml` and `render-image.yml` each gained a `verify` job (front-end tests + build + bridge test; the full backend suite) that the deploy job now `needs`, plus `environment: production`. Branch protection and the `production` environment still need repository admin | `.github/workflows/pages.yml`, `.github/workflows/render-image.yml`, `docs/DEPLOYMENT_GUIDE.md` |
| 2026-12-09 | **Backup sizing measured**: empty-schema dump 123,157 bytes; one lecture (40k-char transcript + 15 KB pack + 61 KB embeddings) adds 106,382 bytes to a dump. Table to 400 students, and the off-host destination recorded as BLOCKED with its size (~42 MB/month at 100 students, ~460 MB retained) | `docs/PRODUCTION_READINESS.md`, `docs/DATABASE_SCHEMA.md` |
| 2026-12-09 | `docs/AI_SYSTEM.md` and `docs/UNIVERSAL_ANATOMY_ATLAS.md` written (the atlas one is design only and says so) | `docs/` |
| 2026-12-09 | Corrected a factual error in `docs/DATABASE_SCHEMA.md`: the lecture text column is `lectures.transcript`, not `md` | `docs/DATABASE_SCHEMA.md` |
| 2026-12-09 | `scripts/restore_drill.sh`: dumps a database, restores it into a scratch database on the same server, compares 13 table counts, cleans up, and never writes to the source. **Run for real** against PostgreSQL 16 with the full migrated schema: PASSED. Two URL-derivation bugs and a pg_dump/server version mismatch were found and fixed by running it | `scripts/restore_drill.sh` (new) |
| 2026-12-09 | `docs/PRODUCTION_READINESS.md`: an honest verdict, what is verified, what is not, backup/RPO/RTO constrained to the free Neon plan with paid options listed separately and unquoted, and a 10-item launch checklist | `docs/` |
| 2026-12-09 | Storage abstraction: `backends.py` with a `Storage` protocol, `LocalStorage`, a single `storage_key()` and a `health()` probe; `storage.py` now writes, adopts, deletes and sweeps through the backend instead of raw `os` calls. Same paths, same permissions, same behaviour: 18 upload tests + 304 tests in two chunks re-run green | `backend/app/lectures/backends.py` (new), `backend/app/lectures/storage.py` |
| 2026-12-09 | `docs/STORAGE_ARCHITECTURE.md`: what is durable and what is not, the policy the code enforces, the six storage guarantees that already hold, and the exact interface A3 has to add | `docs/` |
| 2026-12-09 | `docs/DEPLOYMENT_GUIDE.md` (both run modes, the deploy-on-merge warning, a 12-point pre-deploy checklist, rollback) and `docs/DATABASE_SCHEMA.md` (41 tables by area, relationships, the 38 migrations and the missing 0035) | `docs/` |
| 2026-12-09 | Test suite: schema built once per session, data cleared with TRUNCATE instead of drop/create per test. Full suite re-run in four chunks: **902 passed / 7 skipped, identical to the baseline**, ~270 s -> ~219 s | `backend/tests/conftest.py` |
| 2026-12-09 | D-16 (default colour identity) **resolved as not a defect** after the owner's 2026-12-07 decision was confirmed: «ليل» and «ورد» are the approved palettes, the brief's paper/teal paragraph is stale. No colour was changed | `docs/ENGINEERING_AUDIT.md`, `docs/ROADMAP.md` |
| 2026-12-09 | `docs/SECURITY_AUDIT.md` and `docs/TESTING_GUIDE.md` written | `docs/` |
| 2026-12-09 | Startup secret guard pinned by tests (public default refused in production, short value refused, long value accepted, local runs unaffected) | `backend/tests/test_config_guards.py` (new) |
| 2026-12-10 | `no_backup_provider` gap: three free API options recorded as candidates (Gemini Flash free tier with the quoted free-tier training and human-review terms; Groq free plan; OpenRouter `:free` at 20 req/min and 50 or 1000 req/day depending on credits purchased), each with its source, and the note that the choice is a privacy decision for the owner. No signup, no key, no code change | `docs/IMPLEMENTATION_STATUS.md` |
| 2026-12-10 | Launch constraint recorded: Cloudflare Workers AI's free allocation is 10,000 Neurons per day reset at 00:00 UTC (source: the pricing page; observed live as HTTP 429 `you have used up your daily free allocation of 10,000 neurons`), a question measured at a median of 56.7 Neurons (175 mixed-language), so about 176 same-language questions a day for the whole platform; on exhaustion the provider is benched as `quota_exhausted` with its reset time shown and the student gets a wait-until-2am message, not a wrong answer | `docs/IMPLEMENTATION_STATUS.md` |

No branch has been merged, nothing has been deployed, and no production data or account has been touched.

## Environment facts recorded for the next run

- Python 3.10 in this environment; the project requires >= 3.10 and CI uses 3.12. Both work.
- `pip install -e ".[dev]"` installs in ~20 s; `npm ci` in ~16 s. Tests need no network after install.
- One bash call is capped at ~120 s, so the backend suite is run in file chunks. A single call cannot finish it.
- Headless Chromium works here: `npx playwright install chromium` (125 MB, ~10 s) and
  `chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--no-sandbox'] })` reports
  `WebGL 2.0 (OpenGL ES 3.0 Chromium)` on the SwiftShader driver. So visual checks of the built app are possible
  locally without a cloud browser. A static server with SPA fallback plus a Playwright route stub for `/api/**`
  is enough to render any screen; `playwright` was installed as a dev dependency for the check and then removed
  again, so C2 has to add it back deliberately.
- `pgserver` starts a real PostgreSQL per test session; the `db` fixture recreates the schema per test, which is the
  main cost of the suite (D-12).
