# ذاكر معي (Zaker Ma3y)

Post-recording AI study platform for medical faculties. The product name is «ذاكر معي»; «نبراس» (Nibras) was the working name until 7 December 2026 and still shows up in infrastructure names (the Cloudflare Pages project `nebras`, the Render service `nibras-api`, the Docker image `rfsbfbd/nebras-api`, the `MSP_`/`NIBRAS_` environment prefixes). No trademark check has been done.

Stack: Angular 22 (custom RTL design, no UI kit), FastAPI, PostgreSQL (16 locally, 18.7 on the live database), a separate worker, Docker Compose.

## Status (honest)
Built and tested without any AI key: signup with academic profile, 3-day trial, one-subject limit, lock and WhatsApp unlock, upload (text, PDF with text, audio), per-account quotas, deletion, Notebook (write, draw, photos with named regions, print), admin console, EN/AR, library with sticker board and 3D viewer, "my subjects", queue/worker, audit.

AI is connected and on in the live deployment: the admin console has OpenRouter (key from the environment) as the primary provider and Cloudflare Workers AI (`@cf/openai/gpt-oss-120b`) as the fallback, behind an emergency stop switch, per-account hourly caps and admin alerts. On 9 December 2026 the console reported 12 requests and 18,473 tokens through OpenRouter for that day.

Tested against a real model on 28 November 2026 (Gemini free tier, fictional content, real Chrome at 390px): pack build, summary with citations, in-lecture Q&A, abstaining outside the lecture, the labelled "from outside the lecture" answer, quiz, AI cards, and a 35-second Arabic recording transcribed. Steps, results and the bugs it found: `docs/REAL_AI_TEST.md`. Not proven yet: reliability at scale, other models, rate limits under load, and quality on real lectures. The test-only FakeProvider is never imported by the app.

Live on the free tier: front end on Cloudflare Pages (<https://nebras-9d6.pages.dev>), API on Render,
PostgreSQL on Neon, deployed by GitHub Actions. `docs/PRODUCTION_STATE.md` has the topology and the missing
configuration, but it was written on 7 December 2026 and predates the AI providers being configured.

Not built or not decided: automatic delivery of verification codes, generated illustrations (paid tier),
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
    cd backend && pip install -e ".[dev]" && pytest      # real PostgreSQL via pgserver, including the Alembic upgrade and the model drift check
    cd web && npm ci && npx ng test --watch=false        # component tests (vitest through Angular)
    ./scripts/smoke.sh                                    # container smoke test (needs Docker)
CI: `.github/workflows/ci.yml` runs on every push (backend tests, Angular tests and build, the `/api` bridge tests, the container smoke test). `.github/workflows/render-image.yml` builds the API image on backend changes and `.github/workflows/pages.yml` deploys the front end.

## Secrets
Nothing secret is in code or images. Config is environment only (see .env.example). Collect the AI key out-of-band, never in chat or git. Provider keys added in the admin console are stored encrypted with `MSP_SECRET_KEY`.

## Licences
No licence has been chosen for this code yet. Third-party material keeps its own terms and is credited where it is used: `docs/FREE_SOURCES.md`, the credit line in `tools/models/README.md`, and the `source_url`/`license` fields on each asset in `backend/app/library_content/manifest.json`.
