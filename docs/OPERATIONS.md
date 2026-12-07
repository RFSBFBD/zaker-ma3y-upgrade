# Operations notes

## Current deployment
See `docs/PRODUCTION_STATE.md`: the front end is on Cloudflare Pages, the API on Render and the
database on Neon. GitHub Actions is enabled again and every push runs `ci` (backend tests, Angular
build + component tests, and the `scripts/smoke.sh` container smoke test), so the "no container has
been built since schema 0001" note below is out of date.

## GitHub Actions safety pause (historical, 2026-11-25)
- Original setting: Actions ENABLED (GitHub default). The workflow .github/workflows/ci.yml ran twice (one failed on packaging, one passed) and one run was cancelled before starting.
- On 2026-11-25 18:57 (Cairo) Actions was DISABLED for this repo through the API (`PUT /repos/RFSBFBD/med-study-platform/actions/permissions {"enabled": false}`) so no push can consume GitHub-hosted runner minutes while billing status is unverified (the account's payment method and budgets could not be read with the available token).
- To restore, after the owner decides: Repo Settings > Actions > General > "Allow all actions", or `PUT .../actions/permissions {"enabled": true}`. Then check the account's billing budgets first.
- Until then: run tests locally (`cd backend && pytest`) and the container smoke test on a machine with Docker (`./scripts/smoke.sh`).

## Launch-blocking configuration (nothing is guessed)

| Item | State in the repo | What is required |
| --- | --- | --- |
| WhatsApp unlock number | Empty by default. The locked screen shows no WhatsApp link, only a note that the contact is not set up. | The admin sets `whatsapp_number` (digits only, country code first, 8-15 digits) in the admin console. No personal number is baked in. |
| AI key (`MSP_GEMINI_API_KEY`) | Absent. The app says "AI not connected"; AI features are untested against a real provider. | Put the key in `.env` on the host only after the provider's data terms are reviewed. Never in the image or the repo. |
| `POSTGRES_PASSWORD` | Required by compose (`:?`), no default. | Set a strong value in `.env`. |
| HTTPS / `MSP_SECURE_COOKIES` | `true` in the prod overlay. | Terminate TLS in front of the web container; cookies will not work over plain HTTP in prod. |
| Backups | None configured. | Schedule `pg_dump` of the database and a snapshot of the `media` volume before real students use it. |
| Latest container smoke | The only container smoke that ever passed (CI run 45658828596, commit dfbe826) ran at schema 0001; migrations 0002 and 0003 and everything after were never smoke-run in containers (Actions paused, no Docker engine in the build sandbox). | Run `scripts/smoke.sh` on a machine with Docker, or re-enable Actions once cost is cleared. |
| Recorder | Tested in desktop Chrome with a fake microphone only. | Test real microphones and Safari/iOS (MP4 recording) before launch. |

## Moving to a VPS later (not done, not tested on a server)
Hosting is postponed; testing runs on the owner's machine. The stack is already containerised, so a VPS move should be:
1. Install Docker and Docker Compose on the VPS, clone the repo, copy `.env.example` to `.env`, set strong `POSTGRES_PASSWORD` and `MSP_SECRET_KEY`, and `MSP_CORS_ORIGINS` to the real https origin.
2. Set `MSP_SECURE_COOKIES=true`. Run `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d`.
3. Put a reverse proxy with HTTPS (for example Caddy or nginx with Let's Encrypt) in front. HTTPS is not set up in this repo.
4. Back up the Postgres volume and the uploads volume yourself; no backup job exists yet.
5. Admin page: set the WhatsApp unlock number (stored in the database, not in code) and add the AI key from the AI Management page.
Open: a Docker build on the latest schema has not been run in the sandbox (no Docker there).

## Deleted accounts
A student's delete request disables the account at once and keeps the data for 15 days (DELETED_RETENTION_DAYS). An admin can restore it from the admin page in that window. The worker, and the admin user list, erase accounts past 15 days (existing tombstone rules then apply).
