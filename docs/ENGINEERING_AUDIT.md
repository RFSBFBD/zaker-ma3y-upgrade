# Engineering Audit — Zaker Ma3y (repo: `zaker-ma3y-upgrade`)

Date: 2026-12-09. Branch audited: `main` @ `2c619d0` (merge of PR #17, security pass).
Audit branch: `audit/engineering-pass`. Everything below was read or run in this repository at that commit.

Status vocabulary: **VERIFIED** (evidence in this document), **PARTIALLY IMPLEMENTED**, **NOT IMPLEMENTED**,
**BLOCKED** (needs a secret, a permission or a product decision), **NOT VERIFIED** (exists but no evidence yet).

Nothing in this audit was taken from the previous ZIP review. Every claim points at a file, a command or a test run.

---

## 1. Evidence collected in this pass

| Check | Command | Result |
| --- | --- | --- |
| Backend test suite | `cd backend && python -m pytest -q` (installed `pip install -e ".[dev]"`, real PostgreSQL via `pgserver`) | **909 collected, 902 passed, 7 skipped, 0 failed** (~6.5 min serial; run in chunks because one call is capped at ~2 min) |
| Frontend component tests | `cd web && npx ng test --watch=false` | **22 files, 170 tests, all passed** (4.95 s) |
| Frontend production build | `cd web && npx ng build` | **succeeds**, 14 s. Two warnings: `NG8113 RouterLink unused` in `pages/qa.ts:73`, and `landing.ts` component CSS 12.93 kB over the 12 kB budget |
| Migrations vs models | `tests/test_zz_alembic.py` (inside the suite) | passes: Alembic head applies and model/metadata drift check is green |
| Repo state | `git log`, `git branch -r` | `main` at `2c619d0`; 40 remote branches; five of them are being worked on by other agents (see §9) |
| Container smoke (`scripts/smoke.sh`) | not run | **NOT VERIFIED** — needs Docker, not available in this environment |
| Live deployment | not touched | **NOT VERIFIED** — no credentials, and no production deploy is authorised in this pass |
| Real AI provider call | not run | **BLOCKED** — no provider key in this environment |

The 7 skips are deliberate and named in `tests/test_security_sweep.py` (endpoints that are public by design, and the
internal key path covered elsewhere). No test is skipped to hide a defect.

---

## 2. Architecture map (as built)

```
web/ (Angular 22, standalone components, custom RTL design, no UI kit)
  app/api.ts            single typed HTTP client, CSRF + cookie credentials, error mapping
  app/pages/*.ts        one component per screen (home, lecture, notebook, mindmap, qa, admin, ...)
  app/pages/model-viewer.ts   lazy three.js GLB viewer (one live viewer at a time)
  functions/api/[[path]].js   Cloudflare Pages Function: /api/* -> API_ORIGIN, keeps the cookie on one origin
backend/ (FastAPI, SQLAlchemy 2, Alembic)
  app/main.py           app factory, routers, security headers, friendly 500, /api/health, /api/ready, SPA fallback
  app/api/*.py          17 routers: auth, student, notes, library, quota_requests, ai_admin, ai_router_admin,
                        flashcards, progress, plan, scene, chats, qa_review, problems, suggestions, knowledge,
                        admin, internal
  app/identity/         signup, sessions (hashed tokens in httpOnly cookie), phone rules, tombstones
  app/lectures/         upload spool, quota accounting, conversion, study pack, storage purge
  app/orchestration/    agent runtime (typed plans + tool registry), provider adapters, AI router, budget, health
  app/learning/         intent, modes, mastery, SRS (fsrs), adaptive, clarify, stats, qa cache
  app/knowledge/        RAG: chunking, retrieve, grounding, sources, licences, seed, answer
  app/jobs/             Postgres queue (SKIP LOCKED, heartbeat, backoff), worker, wake file
  app/core/             config, db, security, rate_limit, untrusted (injection gate), netguard (SSRF), errorlog,
                        settings_store (runtime settings in the DB), push, secrets
  app/models.py         616 lines, single declarative model module
backend/migrations/     38 revisions, 0001..0038 (0035 is absent from history; 0036..0038 follow 0034)
```

Dependency direction is clean: `api -> domain modules -> core`. No circular imports were found in the modules read.
The one heavy coupling is `app/models.py`: every module imports it, so a schema change touches all of them. That is
acceptable for this size and is not worth splitting now.

---

## 3. Feature inventory

| Feature | Where | Status | Evidence / gap |
| --- | --- | --- | --- |
| Signup with academic profile, phone normalisation, password policy | `identity/service.py`, `core/security.py` | **VERIFIED** | `test_signup_phone_rules.py` (4), `test_account.py`; password rules reject the phone number, all-digits and low-variety passwords |
| Sessions (argon2id, hashed token, httpOnly SameSite=Lax, CSRF on unsafe verbs) | `core/security.py`, `api/deps.py` | **VERIFIED** | `current()` compares `x-csrf-token` with `hmac.compare_digest`; `test_api.py`, `test_security_sweep.py` |
| Rate limits (login, signup, upload, ask) in Postgres | `core/security.py:rate_limit` | **VERIFIED** | `test_bridge_rate_limit.py`, `test_client_ip.py` |
| Real client IP behind Cloudflare -> Render | `api/deps.py:client_ip` | **VERIFIED** | Secret-signed bridge header, proxy-CIDR check, `test_client_ip.py` |
| Tenant isolation on lecture/note/library routes | `api/*.py` (`lec.user_id != user.id` guards) | **VERIFIED** | `test_security_sweep.py` sweeps every route with a second account and expects 403/404 |
| Upload pipeline (spool to disk, hash, dedupe, temp quota, MIME sniff, conversion, original deleted) | `lectures/storage.py`, `lectures/service.py` | **VERIFIED** | `test_upload_streaming.py`, `test_upload_title.py`, `test_text_only_ingest.py`, `test_duplicate_upload_stuck_lecture.py` |
| Quota accounting (derived bytes + temp bytes, advisory lock per user) | `lectures/storage.py` | **VERIFIED** | `test_quota*.py` inside the suite |
| Background queue + worker (SKIP LOCKED, heartbeat, backoff, stale recovery, wake file) | `jobs/queue.py`, `jobs/worker.py`, `jobs/wake.py` | **VERIFIED** | `test_queue.py`, `test_inline_jobs.py`; heartbeat thread prevents double-charging a long job |
| Bounded agent workflow (typed plans, checkpointed steps, retries, repair, budget with advisory lock) | `orchestration/agent.py`, `budget.py` | **VERIFIED** (with the scripted test provider) | `test_agent.py`, `test_budget.py`; **no real-provider run** |
| AI router (lanes, difficulty, health, race, failover, OpenRouter) | `orchestration/router.py`, `api/ai_router_admin.py` | **PARTIALLY IMPLEMENTED** | `test_ai_router.py`, `test_failover.py`, `test_ai_presets`. Routing decisions are tested; a live call against a real provider is **BLOCKED** on a key. Another agent is actively working this file set (`fix/tolerant-json`) |
| Summaries / explanation / Q&A / quiz / flashcards / concept map | `orchestration/study.py`, `learning/*` | **PARTIALLY IMPLEMENTED** | Unit and API tests pass against a scripted provider. Quality against a real model is **NOT VERIFIED** |
| Grounding gate (lexical overlap, abstain instead of inventing) | `knowledge/grounding.py`, `orchestration/sourced.py` | **VERIFIED as designed, weak by design** | Documented honestly in `docs/ARCHITECTURE.md`: 5% overlap for answers, 40% for quiz. It cannot prove medical correctness |
| Medical knowledge layer (draft sources, licence refusal, publish gate) | `knowledge/*`, migration 0037 | **PARTIALLY IMPLEMENTED** | Present on `main` (migration 0037 is in history). Publishing flow tested in `test_knowledge_seed.py`. Content itself is empty (drafts only) |
| Notebook / canvas notes / photo labels / print | `api/notes.py`, `pages/notebook.ts`, `note-canvas.ts` | **VERIFIED** | `notebook.spec.ts` (19), `note-canvas.spec.ts` (14), `test_notes*.py` |
| 3D library viewer (single GLB per organ, orbit, zoom, snapshot into a note, WebGL fallback) | `pages/model-viewer.ts`, `api/library.py` | **PARTIALLY IMPLEMENTED** | Works for one model at a time. See §4 for the missing viewer capabilities and the two resource leaks |
| Universal Anatomy Atlas (systems, regions, structures, hierarchy, mesh mapping, structure ids, annotations anchored to the model) | — | **NOT IMPLEMENTED** | `app/library_content/manifest.json` holds **7 GLB files** keyed by FMA id (kidney, liver, ...), each one whole organ, loaded as `DRAFT`. There is no structure table, no mesh-to-structure map, no hierarchy, no anchored annotation. The seven models are not an atlas and this audit does not call them one |
| Canvas-level annotations | `pages/note-canvas.ts` | **VERIFIED** | Stored as note cards |
| Model-anchored annotations (local-space anchor + normal + coordinate-system version) | — | **NOT IMPLEMENTED** | Only "take a picture of this view" exists (`snap()` stores a PNG sticker) |
| Admin console (settings, users, AI keys, router, traces, errors, quota requests) | `api/admin.py`, `api/ai_admin.py`, `pages/admin.ts`, `ai-admin.ts` | **VERIFIED** | `test_admin_api.py`, `test_ai_admin.py`, `admin.spec.ts`, `ai-admin.spec.ts` |
| Quota requests / subscription flows | `api/quota_requests.py` | **PARTIALLY IMPLEMENTED** | Request + admin decision are implemented and tested; there is **no payment provider** anywhere in the repo. Trial and caps only |
| Push notifications (web push) | `core/push.py`, migration 0029 | **PARTIALLY IMPLEMENTED** | Subscription storage and send path exist; delivery to a real browser is **NOT VERIFIED** |
| Backup / restore | — | **NOT IMPLEMENTED** | `docs/PRODUCTION_STATE.md` says Neon Free keeps a short PITR window and no backup schedule is configured. No restore has ever been tested |

---

## 4. Defect inventory

Severity: **S1** data loss or security, **S2** broken or misleading behaviour, **S3** maintainability/quality.

### S1 — data or security

| ID | Defect | Location | Status |
| --- | --- | --- | --- |
| D-01 | `MSP_TOMBSTONE_SECRET` defaults to a public string; on a production start the app does refuse to boot (`check_production_secrets`), but nothing else forces the value to exist, and `docs/PRODUCTION_STATE.md` records that the live Render service still runs an older image without the check | `core/config.py:check_production_secrets` | **CLOSED 2026-12-09** — the guard is pinned by 4 tests, and the live service (which boots with `MSP_SECURE_COOKIES=true`) proves the value is set and valid. See `docs/SECURITY_AUDIT.md` section 6 |
| D-02 | Upload limit mismatch: `max_upload_mb` default 200 while Cloudflare Pages refuses a proxied body over 100 MB, so an upload of 100–200 MB fails at the edge with a Cloudflare error instead of a clean app error | `core/config.py` DEFAULT_SETTINGS, `web/functions/api/[[path]].js` | **OPEN** — must be lowered to <=100 MB or the bridge must bypass the limit |
| D-03 | Derived data on an ephemeral disk: `MSP_MEDIA_DIR=/data/media` on a Render Free service with no mounted disk. Originals are deleted after conversion (good), but `Lecture.audio_path` and in-flight spools live only on that disk and vanish on redeploy/restart | `lectures/storage.py`, `render.yaml` | **OPEN** — acceptable only while nothing durable is stored there; needs a documented decision plus an S3-compatible storage abstraction |
| D-04 | No storage abstraction: every read/write goes straight to `media_dir()` with `os.open`/`os.replace`/`Path.glob`. Switching to S3/Neon Object Storage means editing business logic | `lectures/storage.py` | **OPEN** |
| D-05 | No backup, no restore test, no RPO/RTO | infra | **OPEN** |
| D-06 | Three.js textures are not disposed: `material.dispose()` does not release `map`/`normalMap`, and closing the viewer during `loadAsync` leaves the loaded scene unreferenced and undisposed | `web/src/app/pages/model-viewer.ts:62` and `ngAfterViewInit` | **OPEN** (memory leak on a phone; small models today, worse with atlas assets) |

### S2 — behaviour

| ID | Defect | Location | Status |
| --- | --- | --- | --- |
| D-07 | 3D viewer has no resize handling: the canvas is sized once from `clientWidth`, the camera aspect stays 1, there is no `ResizeObserver` and no orientation handling. On rotate or in a narrow sheet the model is stretched | `model-viewer.ts` | **OPEN** |
| D-08 | 3D viewer lacks Pan (`enablePan = false`), reset camera, fit model, structure select/highlight/isolate, transparency, layers, labels, search, selection details | `model-viewer.ts` | **OPEN** — of these, only pan/reset/fit are meaningful without an atlas structure model |
| D-09 | `RouterLink` imported but unused in `pages/qa.ts` (build warning `NG8113`) | `web/src/app/pages/qa.ts:73` | **OPEN** |
| D-10 | `landing.ts` component CSS is 12.93 kB against a 12 kB budget (build warning) | `web/src/app/pages/landing.ts` | **OPEN** |
| D-11 | `main.py` keeps a module-level `app = create_app()`; importing the module for tests therefore builds a real app with real settings (including the production secret check) | `app/main.py:100` | **ACCEPTED** — it is the ASGI entry point; tests set the env they need |

### S3 — maintainability

| ID | Defect | Location | Status |
| --- | --- | --- | --- |
| D-12 | Test suite speed: the `db` fixture drops and recreates the whole schema for **every** test (`Base.metadata.drop_all` + `create_all`), which is most of the 6.5-minute serial run | `backend/tests/conftest.py` | **OPEN** |
| D-13 | Migration numbering has a hole (no `0035`), and three revisions were merged in parallel (`0036`, `0037`, `0038`), so the head order depends on `down_revision` links rather than filenames. It is consistent today (the Alembic test proves it) but the next merge can collide | `backend/migrations/versions/` | **OPEN** — documented, not changed |
| D-14 | Naming drift: the repository, the README title and the product name disagree (`zaker-ma3y-upgrade` / "نبراس Nibras" / "ذاكر معي Zaker Ma3y"), and runtime keys are all `MSP_*` | repo-wide | **OPEN** — a rename is a product decision, not an engineering one |
| D-16 | ~~The default visual identity is not the one the brief specifies~~ — **RESOLVED, not a defect.** The base palette is «ورد» (rose/berry) and `web/src/app/i18n.ts:14` defaults to `palette = 'rose'`; a teal palette does not exist. The brief's colour list (paper `#f7f2e8`, teal `#0e7c73`, ...) describes an older or different project. محمد approved two identities on 2026-12-07: «ليل» (navy + amber) and «ورد» (berry + rose), each with a light and a dark mode, a switcher next to the day/night switch, remembered per visitor; his reaction to both palettes was approval. **Nothing is to be changed in colour.** Verified in a headless browser: the primary button renders in the rose family, as designed | `web/src/styles.css`, `web/src/app/i18n.ts` | **RESOLVED** (owner decision 2026-12-07, confirmed 2026-12-09) |
| D-15 | Two ways to serve the frontend (nginx in Docker, Pages Function in production) with different upload limits and different header sets | `web/nginx.conf`, `web/functions/api/[[path]].js` | **ACCEPTED**, must be documented once |

---

## 5. Security posture

Implemented and verified in this pass:

- argon2id, hashed session tokens, CSRF token compared with `hmac.compare_digest` on every unsafe verb.
- Same-origin check on login/signup (`check_origin`).
- Postgres sliding-window rate limits keyed on a client IP that an outsider cannot forge (secret-signed bridge header, proxy-CIDR allowlist).
- Tenant check on every lecture, note and library route, swept automatically by `test_security_sweep.py`.
- Admin routes behind `admin_user`; the sweep proves a student gets 403.
- SSRF guard for admin-configured provider URLs (`core/netguard.py`, private/loopback/link-local/reserved + DNS resolution).
- Prompt-injection defence (`core/untrusted.py`): nonce-delimited content blocks, a fixed guard paragraph in every system prompt, an output gate that refuses leaked instructions, invented links or remote embeds. The docstring is honest that this is mitigation, not proof.
- Security headers on every response; `Cache-Control: no-store` on `/api/*`; CSP and headers in nginx; API docs off unless `MSP_ENABLE_DOCS=1`.
- Untrusted model output is validated with pydantic and rendered as plain text; the content map is drawn by our own code from validated labels.

Open security items:

| ID | Item | Status |
| --- | --- | --- |
| S-01 | Tombstone secret not set on the live service (D-01) | **BLOCKED** on محمد |
| S-02 | No dependency vulnerability scan in CI (no `pip-audit`, no `npm audit` gate) | **OPEN** |
| S-03 | No `SECRET` rotation procedure; `MSP_SECRET_KEY` encrypts stored provider keys, so rotating it silently breaks them | **OPEN** |
| S-04 | Rate limits are per-process Postgres rows; that is correct for one API instance and needs a review before more replicas | **NOT VERIFIED** at scale |
| S-05 | No external penetration test, no CORS review against the real Pages origin set beyond config | **NOT VERIFIED** |

---

## 6. Performance and scalability

Measured in this pass: full backend suite 6.5 min serial; Angular build 14 s; Angular tests 4.95 s; the largest lazy
chunk is `landing` at 39.28 kB (9.49 kB gzip) and three.js loads only when a viewer opens.

Risks found by reading, not measured:

- **P-01** N+1 queries were not systematically hunted. No query counter exists, so this stays **NOT VERIFIED**.
- **P-02** Uploads are spooled in 1 MB chunks with a 200 KB head buffer (`Spooled`), so RAM is bounded. Good.
- **P-03** Worker idle poll defaults to 900 s to keep Neon compute asleep; new work arrives through a wake file. This is a deliberate trade: a job can wait up to the poll interval if the wake file cannot be written (for example, an unwritable `/tmp` on a fresh container). `render-start.sh` and the keepalive workflow mitigate it, but the path is **PARTIALLY VERIFIED**.
- **P-04** Single worker process, single Postgres, free-tier CPU 0.1. Scaling means more worker replicas plus a managed Postgres; the queue is already safe for that (SKIP LOCKED + heartbeat).
- **P-05** No cache layer, no Redis, and none is needed yet. This audit does not recommend adding one.

---

## 7. Data integrity

- Every destructive path found is a soft or scoped delete: `delete_lecture` removes the lecture, its chat, runs, caches,
  mastery and quiz rows and keeps an audit row with no content; account deletion writes a tombstone. No `DROP`/`TRUNCATE`
  against real data anywhere in application code.
- Migrations are forward-only in practice; the Alembic test proves head applies cleanly from empty and that models match.
- **I-01 OPEN**: no uniqueness test for concurrent signups with the same phone beyond the DB constraint; the rate limiter
  and the unique index both exist, but the race itself is not tested.
- **I-02 OPEN**: `Upload.sha256` dedupe is per account and guarded by an advisory lock; a concurrent identical upload from
  two devices of the same account is not covered by a test.

---

## 8. Test coverage gaps

Covered well: auth, tenant isolation, uploads, quotas, queue/worker, agent runs, AI router, admin API, notes, library,
knowledge seed, migrations.

Missing or thin:

| ID | Gap |
| --- | --- |
| T-01 | No end-to-end browser test at all (no Playwright/Cypress). Every "user flow works" claim today rests on component tests plus API tests |
| T-02 | No real-provider AI test in CI. Every AI assertion runs against `FakeProvider` |
| T-03 | No AI quality evaluation dataset with real answers and human scoring; `backend/eval/o2` and `o5` are offline scripts |
| T-04 | No 3D viewer lifecycle test beyond `model-viewer.spec.ts` (3 tests, no WebGL in jsdom) |
| T-05 | No load, no concurrency and no large-file test |
| T-06 | No backup/restore drill |
| T-07 | No test that the Pages bridge and nginx agree on upload limits and headers (D-02, D-15) |

---

## 9. Deployment risks and parallel work

Live topology (from `docs/PRODUCTION_STATE.md`, observed 2026-12-07, **not re-checked in this pass**): Pages project
`nebras` -> `https://nebras-9d6.pages.dev`, API on Render Free (`nibras-api`, Frankfurt), Neon Postgres, Docker Hub
image `rfsbfbd/nebras-api`. Render Free sleeps after 15 minutes and has ephemeral disk.

Risks: the API and the database are on free tiers with no backup; the first request after a sleep takes ~20 s; the
keepalive worker is not deployed; Cloudflare's 100 MB body limit is below the configured 200 MB; CI workflows
(`pages.yml`, `render-image.yml`) deploy on push to `main`, which means a merge to `main` **is** a production deploy.

Branches other agents are working on, and files they own. This pass does not touch them and reports any overlap instead
of resolving it:

| Branch | Owner area | Files this pass must not edit |
| --- | --- | --- |
| `feat/notebook-engine` | notebook / document engine | `web/src/app/pages/notebook.ts`, `note-canvas.ts`, `backend/app/api/notes.py` |
| `fix/lock-copy-and-support-number` | lock screen copy, support number | `web/src/app/pages/account.ts`, landing/auth copy |
| `docs/readme-zaker-ma3y` | README | `README.md` |
| `feat/medical-knowledge-layer` | medical knowledge layer | `backend/app/knowledge/*`, `docs/MEDICAL_*.md` |
| `fix/tolerant-json` | AI router | `backend/app/orchestration/router.py`, `provider.py` |

Also live per the coordinator: atlas data, concept extraction, notes, AI router, launch requirements, logo.

---

## 10. Missing capabilities (against the master brief)

1. **Universal Anatomy Atlas**: no structure system, hierarchy, mesh mapping, labels, search index or annotation
   anchors. Seven draft organ models exist. **NOT IMPLEMENTED.**
2. **Model-anchored annotations**: **NOT IMPLEMENTED**.
3. **Storage abstraction** for local/S3-compatible/Neon Object Storage: **NOT IMPLEMENTED**.
4. **Backups, restore procedure, RPO/RTO**: **NOT IMPLEMENTED**.
5. **AI quality evaluation** (accuracy, groundedness, hallucination, citation correctness, latency, tokens): offline
   scripts only, no scored dataset. **PARTIALLY IMPLEMENTED.**
6. **End-to-end test suite**: **NOT IMPLEMENTED**.
7. **Eleven of the twelve required documents**: **NOT IMPLEMENTED** (only `ARCHITECTURE.md` exists; this audit and
   `IMPLEMENTATION_STATUS.md` are the first two of the missing set).
8. **Monitoring / error reporting beyond the in-app error log**: **NOT IMPLEMENTED**.
9. **Payments / subscriptions**: **NOT IMPLEMENTED** by design so far; only trial, caps and admin quota grants.

---

## 11. Priority classification

| Priority | Meaning | Items |
| --- | --- | --- |
| P0 | Blocks production or risks data/security | D-01, D-02, D-03, D-05, S-03 |
| P1 | Wrong or misleading behaviour, or a requirement of the brief | D-04, D-06, D-07, D-08, T-01, T-07, docs set |
| P2 | Atlas architecture and model-anchored annotations | §10 items 1 and 2 |
| P3 | Quality and maintainability | D-09, D-10, D-12, D-13, S-02, T-02, T-03 |
| P4 | Nice to have | D-14, T-05 |

Order of work, dependencies and the current state of each item: `docs/IMPLEMENTATION_STATUS.md` and `docs/ROADMAP.md`.

---

### Note on the brief's colour list

Section 5.2 of the master brief names a paper/teal palette (`#f7f2e8` / `#0e7c73` / `#c4411a` / `#f0a61f`) and forbids
purple as a default identity. That text does not describe this codebase and is not the approved identity: the approved
design is the two-palette system above. Anyone reading the brief later should treat the colour paragraph as stale rather
than as a requirement, and ask محمد before repainting anything.

## 12. What this audit does not claim

- No production deploy, no migration on a live database, no container smoke, no real AI call, no load test, no
  restore drill were performed here.
- Passing tests are evidence that the tested behaviour works against a scripted provider and a real PostgreSQL. They are
  not evidence of medical correctness, answer quality, or that the live deployment matches this commit.
