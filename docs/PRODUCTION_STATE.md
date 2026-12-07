# Where «نبراس» runs today

Written 2026-12-07, after the first deployment. Everything here was observed on the live services,
not assumed. Anything that was not checked is marked as not checked.

## Topology

| Part | Where | Notes |
| --- | --- | --- |
| Front end (Angular) | Cloudflare Pages, project `nebras` → <https://nebras-9d6.pages.dev> | Direct Upload, built by `.github/workflows/pages.yml` on a push to `main` or `deploy/render-cloudflare` that touches `web/**` |
| API + worker | Render, service `nibras-api` (Frankfurt, Free) → <https://nibras-api-thpw.onrender.com> | Image-backed from `docker.io/rfsbfbd/nebras-api:latest`, start command `sh render-start.sh` (migrations, library pack, admin bootstrap, then worker + uvicorn in one container) |
| Container image | Docker Hub `rfsbfbd/nebras-api`, tags `latest` and `<git sha>` | Built by `.github/workflows/render-image.yml` on a push that touches `backend/**` |
| Database | Neon, project `nebras`, branch `production`, PostgreSQL 18.7 (Frankfurt) | Schema revision is reported by `GET /api/ready` |
| /api bridge | `web/functions/api/[[path]].js` | Forwards `/api/*` to `API_ORIGIN` so the httpOnly session cookie stays on one origin |

## Environment on the Render service

Set: `MSP_DATABASE_URL`, `MSP_SECRET_KEY`, `MSP_ADMIN_PHONE`, `MSP_ADMIN_PASSWORD`,
`MSP_CORS_ORIGINS`, `NIBRAS_CONTACT`, `MSP_SECURE_COOKIES=true`, `MSP_AI_TIER=free`,
`MSP_MEDIA_DIR=/data/media`, `MSP_WORKER_POLL_SECONDS=900`.

Missing, and what each one costs:

| Key | Effect while it is missing |
| --- | --- |
| `MSP_TOMBSTONE_SECRET` | Deleted-account tombstones are keyed with the public default, so a database leak makes stored phone hashes reversible by brute force. A build containing the fail-closed check will not start until this is set. |
| an AI provider key (`MSP_GEMINI_API_KEY`, or `MSP_AI_PROVIDER=cloudflare` + `MSP_CLOUDFLARE_API_TOKEN` + `MSP_CLOUDFLARE_ACCOUNT_ID`) | `capabilities.ai` is false: every AI feature answers "AI not connected". Keys can also be added in the admin console (encrypted with `MSP_SECRET_KEY`), which is the only place they are stored. |

Runtime settings live in the database, not in the environment. Two defaults to change in the admin
console before real students use the site: `whatsapp_number` is empty (the locked screen shows no
unlock link) and `max_upload_mb` is 200 while Cloudflare refuses a proxied body over 100 MB, so
uploads between 100 and 200 MB fail at the edge instead of in the app.

## Checks that were run on this deployment

- `GET /api/health` → `{"ok":true}` on Render and through the Pages bridge.
- `GET /api/ready` → `{"ready":true,"schema":"0033"}` through the bridge, which matches the head in `backend/migrations`.
- Sign-in as the admin in a real Chrome through the Pages URL: dashboard, storage meter and admin console render.
- `ci` (backend tests, Angular build + component tests, `scripts/smoke.sh` container smoke) and `api-image` are green on the deploy commit.

Not checked: a real AI call (no key), a real phone (recording, Safari), uploads near the edge limit,
load, and restore from backup.

## Rolling back

1. Find the previous green `api-image` run, take its commit sha, and set the Render service image to
   `docker.io/rfsbfbd/nebras-api:<sha>` (or re-run `api-image` on that commit and redeploy).
2. The front end rolls back from the Pages dashboard: Deployments → pick the earlier deployment → Rollback.
3. Migrations are forward-only in practice: a rollback of the image does not undo a migration, so
   deploy schema changes separately from feature changes.

## Free-tier limits that decide what happens next

- Render Free: 0.1 CPU / 512 MB, sleeps after 15 minutes without traffic, ephemeral disk, one service
  per workspace. A cold first request takes about 20 seconds, which is visible to whoever opens the
  demo link first. `infra/keepalive` (a Cloudflare cron that hits `/api/health`) exists in the repo
  and is **not deployed yet**.
- Cloudflare Pages Free: 500 builds a month, 100,000 Functions requests a day, 100 MB request body.
- Neon Free: 100 CU-hours a month, 1 GB storage, compute suspends when the allowance is spent. No
  backup schedule is configured; Neon keeps a short point-in-time window on the Free plan.
