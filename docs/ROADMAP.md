# Roadmap — Zaker Ma3y

Numbered, ordered, with the dependency that has to land first. Every task lists the files it will touch so a
conflict with another agent's branch can be seen before the work starts, not after.
Status values: TODO / IN_PROGRESS / BLOCKED / IMPLEMENTED / VERIFIED.

Working rules for this roadmap: one branch per task group, no merge to `main`, no production deploy, no destructive
database operation, no real student data, and every claim of "done" carries a command and its output.

---

## Milestone A — Production safety (P0)

| ID | Task | Severity | Depends on | Files | Status |
| --- | --- | --- | --- | --- | --- |
| A1 | Make the production secret check unavoidable and documented: a startup test that fails closed when `MSP_SECURE_COOKIES=true` and `MSP_TOMBSTONE_SECRET` is missing or short, plus an entry in `docs/ENVIRONMENT_VARIABLES.md` | S1 | — | `backend/app/core/config.py`, `backend/tests/test_config_guards.py` (new), docs | **VERIFIED 2026-12-09** — the guard is pinned by 4 tests, documented, and the live service proves both secrets are set (`docs/SECURITY_AUDIT.md` section 6) |
| A2 | Align the upload limit with the edge: default `max_upload_mb` to 100 and return a clean app error instead of a Cloudflare page; add a test that the bridge and nginx agree | S1 | — | `backend/app/core/config.py`, `web/functions/api/[[path]].js`, `web/nginx.conf`, `backend/tests/test_upload_limits.py` (new) | **IMPLEMENTED** (default pinned to `EDGE_MAX_UPLOAD_MB`; test added. The clean-error path at the edge is still open) |
| A3 | Write `docs/STORAGE_ARCHITECTURE.md` stating what is durable and what is not, then introduce a `Storage` interface (local now, S3-compatible behind the same calls) with no behaviour change | S1 | A3 doc | `backend/app/lectures/storage.py`, new `backend/app/lectures/backends.py`, tests | **PARTIALLY IMPLEMENTED** — doc done; `Storage` protocol + `LocalStorage` added and the upload/purge paths routed through it with identical behaviour (304 tests re-run green). An S3 backend and a `MSP_STORAGE` selector are still to come |
| A4 | Write `docs/PRODUCTION_READINESS.md` with backup, restore, RPO/RTO and a restore drill script that can be run against a scratch database | S1 | — | `docs/`, `scripts/restore_drill.sh` (new) | **PARTIALLY IMPLEMENTED** — doc and drill script done, and the drill **passed** against a real PostgreSQL 16 (dump -> scratch DB -> restore -> 13 row counts matched -> cleanup). Still open: a scheduled off-host dump, retention, and a monthly rehearsal |
| A5 | Document the secret rotation procedure for `MSP_SECRET_KEY` (it encrypts stored provider keys) and add a CI check that no secret-looking value is committed | S2 | — | docs, `.github/workflows/ci.yml` | TODO |

| A6 | Stop a merge to `main` from deploying unverified code | S1 | — | `.github/workflows/pages.yml`, `.github/workflows/render-image.yml`, `docs/DEPLOYMENT_GUIDE.md` | **PARTIALLY IMPLEMENTED** — both deploy workflows now have a `verify` job (front-end tests + build + bridge test; full backend suite) that the deploy job `needs`, and both deploy jobs carry `environment: production`. **BLOCKED on repository admin**: branch protection on `main` requiring `ci` / `pages / verify` / `api-image / verify`, and a `production` environment with required reviewers. A workflow file cannot grant itself that permission |

## Milestone B — Frontend correctness (P1)

| ID | Task | Severity | Depends on | Files | Status |
| --- | --- | --- | --- | --- | --- |
| B1 | 3D viewer resource lifecycle: dispose textures, cancel a load that finishes after close, remove the controls listener, guard state writes after destroy | S1 | — | `web/src/app/pages/model-viewer.ts`, `model-viewer.spec.ts` | **VERIFIED** (8 new tests) |
| B2 | 3D viewer responsiveness: `ResizeObserver`, camera aspect on resize, orientation change, size from the real box (no `clientWidth || 400`) | S2 | B1 | same | **IMPLEMENTED** (ResizeObserver + aspect; not yet observed on a real phone) |
| B3 | 3D viewer controls the brief asks for that make sense without an atlas: pan, reset camera, fit model, with tests | S2 | B1, B2 | same | **IMPLEMENTED** (pan enabled, reset view and fit model buttons; structure select/highlight still needs the atlas) |
| B4 | Clear the two build warnings (`RouterLink` unused in `qa.ts`; `landing.ts` CSS budget) | S3 | — | `web/src/app/pages/qa.ts`, `landing.ts` | **PARTIALLY IMPLEMENTED** (`RouterLink` removed, `NG8113` gone; the CSS budget warning is left as a real signal, not raised) |

## Milestone C — Test infrastructure (P1)

| ID | Task | Severity | Depends on | Files | Status |
| --- | --- | --- | --- | --- | --- |
| C1 | Speed up the backend suite: one schema per session plus a fast truncate between tests instead of `drop_all`/`create_all` per test. Target: full suite under 2 minutes, same results | S3 | — | `backend/tests/conftest.py` | **PARTIALLY IMPLEMENTED** — schema once per session + TRUNCATE per test; full suite ~270 s -> ~219 s (~19%), same 902 passed / 7 skipped. Target not met: the remaining cost is argon2id hashing in the signup fixtures |
| C2 | End-to-end smoke in a real browser (Playwright) over the flows the brief names: signup, login, subject, upload, summary, Q&A, quiz, flashcards, notes, 3D library, admin | S2 | — | `web/e2e/` (new), `package.json`, CI | TODO |
| C3 | A CI job that runs `pip-audit` and `npm audit --omit=dev` and fails on a high advisory | S2 | — | `.github/workflows/ci.yml` | **VERIFIED** - `ci / audit` added; 57 runtime packages clean, front end clean (see `docs/SECURITY_AUDIT.md` section 9) |

## Milestone D — AI study system (P1/P2)

| ID | Task | Severity | Depends on | Files | Status |
| --- | --- | --- | --- | --- | --- |
| D1 | `docs/AI_SYSTEM.md`: the request path from student question to recorded evidence, the router, the budget, the grounding gate and its limits | S2 | — | `docs/` | **VERIFIED** |
| D2 | An evaluation set with real questions and scored answers (accuracy, groundedness, citation correctness, Arabic quality, latency, tokens). Runs offline; never in CI without a key | S2 | a provider key (**BLOCKED**) | `backend/eval/` | BLOCKED |
| D3 | Record a real provider run (one lecture end to end) and publish the numbers, or state plainly that it was not possible | S2 | a provider key (**BLOCKED**) | `docs/AI_SYSTEM.md` | BLOCKED |

## Milestone E — Universal Anatomy Atlas (P2)

| ID | Task | Severity | Depends on | Files | Status |
| --- | --- | --- | --- | --- | --- |
| E1 | `docs/UNIVERSAL_ANATOMY_ATLAS.md`: the data model (systems, regions, structures, hierarchy, relationships, mesh mapping, stable structure ids, provenance, licence, human review) and the asset pipeline rules | S2 | — | `docs/` | **VERIFIED** (design written: 6 tables, the local-space annotation rule, the 10-step import pipeline) |
| E2 | Schema for structures and mesh mapping, with a migration that adds tables and does not touch existing ones | S2 | E1 | `backend/app/models.py`, new migration | TODO |
| E3 | Asset import pipeline: GLB validation (size, mesh count, vertex/index limits, material/texture limits, no external resources), metadata extraction, preview generation, provenance and licence check, publish gate | S2 | E1, E2 | `backend/app/atlas/` (new), `api/library.py` | TODO |
| E4 | Structure-aware viewer: select, highlight, isolate, hide/show, transparency, labels, search | S2 | E2, E3, B1-B3 | `web/src/app/pages/` | TODO |
| E5 | Model-anchored annotations: `structure_id` + mesh id + local-space anchor + normal + coordinate-system version, stored and re-projected on camera move | S2 | E2, E4 | backend + frontend | TODO |
| E6 | Anatomy assets that are licensed and human-reviewed | — | a licensing decision from محمد (**BLOCKED**) | `app/library_content/` | BLOCKED |

## Milestone F — Documentation set (P1)

The brief requires twelve documents; only `ARCHITECTURE.md` existed. This pass adds three.

| ID | Document | Status |
| --- | --- | --- |
| F1 | `docs/ENGINEERING_AUDIT.md` | VERIFIED (this pass) |
| F2 | `docs/IMPLEMENTATION_STATUS.md` | VERIFIED (this pass) |
| F3 | `docs/ROADMAP.md` | VERIFIED (this pass) |
| F4 | `docs/ENVIRONMENT_VARIABLES.md` | **VERIFIED** (this pass) |
| F5 | `docs/SECURITY_AUDIT.md` | TODO |
| F6 | `docs/TESTING_GUIDE.md` | TODO |
| F7 | `docs/DEPLOYMENT_GUIDE.md` | **VERIFIED** (this pass) |
| F8 | `docs/DATABASE_SCHEMA.md` | **VERIFIED** (this pass) |
| F9 | `docs/STORAGE_ARCHITECTURE.md` | **VERIFIED** (this pass; the `Storage` interface itself is still A3) |
| F10 | `docs/AI_SYSTEM.md` | **VERIFIED** (this pass) |
| F11 | `docs/UNIVERSAL_ANATOMY_ATLAS.md` | **VERIFIED** (this pass, design only) |
| F12 | `docs/PRODUCTION_READINESS.md` | **VERIFIED** (this pass) |
| F13 | `README.md` refresh | **NOT THIS BRANCH** — `docs/readme-zaker-ma3y` owns it |

---

## Decisions only محمد can make (recorded, not guessed)

1. ~~**`MSP_TOMBSTONE_SECRET`**~~: **settled 2026-12-09** — already set and valid on Render, and deliberately not rotated (rotating it invalidates existing deleted-account tombstones).
2. **AI provider key**: which provider, paid or free tier. Free tier means Google may use student content, so real
   student data cannot go on it. Blocks D2, D3 and every "AI works" claim.
3. **Upload ceiling**: accept 100 MB (the edge limit) or move uploads off the proxied path.
4. **Durability**: decided 2026-12-09 — keep the 100 MB ceiling for now and build the storage layer so moving off the proxied path later needs no rewrite. `S3Storage` is deferred by that decision, not blocked on a question.
5. **Durability (policy)**: keep the current "originals are deleted, derived data lives in Postgres" policy, or add S3-compatible
   storage. Changes cost and privacy surface.
5. **Atlas assets**: which licensed anatomy source to use, and who reviews the labels.
6. **Render auto-deploy**: settled on 2026-12-09 - stays on. The image is only built after the full backend suite in `api-image`, and `main` is gated by both deploy workflows, so an automatic deploy cannot ship an untested commit. Recorded in `docs/DEPLOYMENT_GUIDE.md` ("Deploy gate").
7. **Colour identity**: settled on 2026-12-09 — the approved palettes are «ليل» and «ورد»; the brief's paper/teal paragraph is stale and no colour is to change. Recorded as D-16 RESOLVED.
7. **Product name**: `zaker-ma3y` / "ذاكر معي" versus the current "نبراس Nibras" in code and docs.
8. **Deploy**: merging to `main` deploys to production today. Confirm that is still intended before any merge.
