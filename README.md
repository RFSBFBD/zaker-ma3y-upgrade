# نبراس (Nibras) - med-study-platform

Post-recording AI study platform for medical faculties. Working name, no trademark check done.

Stack: Angular 22 (custom RTL design, no UI kit), FastAPI, PostgreSQL 16, a separate worker, Docker Compose.

## Status (honest)
Built and tested without any AI key: signup with academic profile, 3-day trial, one-subject limit, lock and WhatsApp unlock, upload (text, PDF with text, audio), per-account quotas, deletion, Notebook (write, draw, photos with named regions, print), admin console, EN/AR, library with sticker board and 3D viewer, "my subjects", queue/worker, audit.
Built but NOT tested against a real model (scripted test provider only; two fictional Free-tier runs on another provider): audio transcription, summary/explanation/map, Q&A, quiz and adaptive difficulty. Without a key the app says "AI not connected". The test-only FakeProvider is never imported by the app.
Live on the free tier: front end on Cloudflare Pages (<https://nebras-9d6.pages.dev>), API on Render,
PostgreSQL on Neon, deployed by GitHub Actions. Where it runs, what is configured and what is still
missing: `docs/PRODUCTION_STATE.md`.
Not built or not decided: an AI provider key in the deployment (every AI feature says "AI not
connected" until one is added), automatic delivery of codes, generated illustrations (paid tier),
backups, a real content library (8 draft items, none published), specialist review of Arabic medical labels. The full list with evidence is docs/REQUIREMENTS_MATRIX.md; free content sources are in docs/FREE_SOURCES.md.

## Medical knowledge layer (branch `feat/medical-knowledge-layer`, not merged)
Medical answers can only come from the student's own content plus an approved, licensed, credited reference
library, and every sentence carries the reference it came from. A sentence with no reference, with a figure its
reference does not contain, or with almost none of its words in its reference is removed; if too little survives,
the answer abstains with a plain sentence. Sources start as drafts and are only quotable after an admin publishes
them; NC/ND licences are refused. Simplification style is set by a written guide plus few-shot examples in the
prompt, with no training and no spend. Design, runbook, measurements and limits: `docs/MEDICAL_KNOWLEDGE.md`.
Small-model / LoRA options with costs and the consent rule for training data: `docs/MEDICAL_FINETUNE_OPTIONS.md`.
Nothing in the existing `answer` plan changed.

## Run (Docker)
    cp .env.example .env   # set POSTGRES_PASSWORD
    docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
    # open http://localhost:8080
    # create an admin: docker compose run --rm -e MSP_ADMIN_PASSWORD=... api python -m app.seed_admin 01XXXXXXXXX
Production overlay: `-f docker-compose.yml -f docker-compose.prod.yml` (secure cookies, read-only filesystems). Put it behind HTTPS.

## Tests
    cd backend && pip install -e ".[dev]" && pytest      # real PostgreSQL via pgserver
    cd web && npm ci && npx ng test --watch=false        # component tests (vitest through Angular)
    ./scripts/smoke.sh                                    # container smoke test (needs Docker); CI ran it once (schema 0001 only); Actions is currently paused, see docs/OPERATIONS.md
CI: .github/workflows/ci.yml (backend tests, Angular build, container smoke).

## Secrets
Nothing secret is in code or images. Config is environment only (see .env.example). Collect the AI key out-of-band, never in chat or git.
