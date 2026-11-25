# نبراس (Nibras) - med-study-platform

Post-recording AI study platform for medical faculties. Working name, no trademark check done.

Stack: Angular 22 (custom RTL design, no UI kit), FastAPI, PostgreSQL 16, a separate worker, Docker Compose.

## Status (honest)
Works without an AI key: signup with academic profile, 3-day trial, one-subject limit, lock and WhatsApp unlock, upload, text/PDF(with text) to Markdown, per-account quotas, deletion, admin console, queue/worker, audit.
Needs a Gemini key and is NOT tested against the real API: audio transcription, summary/explanation/map generation, Q&A. Without a key the app says "AI not connected". The test-only FakeProvider is never imported by the app.
Not built yet: adaptive evaluation (diagnostic, quiz, mastery), admin UI for per-user quotas and run traces, Angular tests. See docs/ARCHITECTURE.md.

## Run (Docker)
    cp .env.example .env   # set POSTGRES_PASSWORD
    docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
    # open http://localhost:8080
    # create an admin: docker compose run --rm -e MSP_ADMIN_PASSWORD=... api python -m app.seed_admin 01XXXXXXXXX
Production overlay: `-f docker-compose.yml -f docker-compose.prod.yml` (secure cookies, read-only filesystems). Put it behind HTTPS.

## Tests
    cd backend && pip install -e ".[dev]" && pytest      # real PostgreSQL via pgserver
    ./scripts/smoke.sh                                    # container smoke test (needs Docker); CI ran it once (schema 0001 only); Actions is currently paused, see docs/OPERATIONS.md
CI: .github/workflows/ci.yml (backend tests, Angular build, container smoke).

## Secrets
Nothing secret is in code or images. Config is environment only (see .env.example). Collect the AI key out-of-band, never in chat or git.
