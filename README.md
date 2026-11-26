# نبراس (Nibras) - med-study-platform

Post-recording AI study platform for medical faculties. Working name, no trademark check done.

Stack: Angular 22 (custom RTL design, no UI kit), FastAPI, PostgreSQL 16, a separate worker, Docker Compose.

## Status (honest)
Built and tested without any AI key: signup with academic profile, 3-day trial, one-subject limit, lock and WhatsApp unlock, upload (text, PDF with text, audio), per-account quotas, deletion, Notebook (write, draw, photos with named regions, print), admin console, EN/AR, library with sticker board and 3D viewer, "my subjects", queue/worker, audit.
Built but NOT tested against a real model (scripted test provider only; two fictional Free-tier runs on another provider): audio transcription, summary/explanation/map, Q&A, quiz and adaptive difficulty. Without a key the app says "AI not connected". The test-only FakeProvider is never imported by the app.
Not built or not decided: password reset and phone verification, generated illustrations (paid tier), hosting/HTTPS/backups, real content library (8 draft items only), specialist review of Arabic medical labels. The full list with evidence is docs/REQUIREMENTS_MATRIX.md; free content sources are in docs/FREE_SOURCES.md.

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
