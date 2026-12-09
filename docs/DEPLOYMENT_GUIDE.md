# Deployment guide

Written from the files in this repository on 2026-12-09: `render.yaml`, `docker-compose*.yml`, `backend/Dockerfile`,
`backend/render-start.sh`, `web/Dockerfile`, `web/nginx.conf`, `web/functions/api/[[path]].js`, and the four workflows
under `.github/workflows/`. The live topology is described in `docs/PRODUCTION_STATE.md` (observed 2026-12-07).

**Nothing in this pass deployed anything.** Where a fact about the live services is repeated here it comes from
`docs/PRODUCTION_STATE.md` and was not re-checked today; it is marked as such.

## Two ways to run it

### 1. Docker Compose (local, and the smoke test)

```bash
cp .env.example .env          # set POSTGRES_PASSWORD, and MSP_TOMBSTONE_SECRET if you want production-like behaviour
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
# http://localhost:8080
docker compose run --rm -e MSP_ADMIN_PASSWORD=... api python -m app.seed_admin 01XXXXXXXXX
```

Production overlay: add `-f docker-compose.prod.yml` (secure cookies, read-only filesystems). Put it behind HTTPS.

Services: `db` (PostgreSQL 16), `migrate` (one-shot Alembic upgrade), `api` (FastAPI), `worker` (the same image, running
the queue worker), `web` (nginx serving the built Angular app and proxying `/api`).

`./scripts/smoke.sh` starts the stack and checks that it answers. CI runs it as the `containers` job. **It was not run in
this pass** (no Docker in the environment).

### 2. Cloudflare Pages + Render + Neon (the live shape)

| Part | Where | How it gets there |
| --- | --- | --- |
| Front end | Cloudflare Pages project `nebras` -> `https://nebras-9d6.pages.dev` | `.github/workflows/pages.yml`, Direct Upload, on a push to `main` or `deploy/render-cloudflare` that touches `web/**` |
| `/api` bridge | Pages Function `web/functions/api/[[path]].js` | shipped with the front end; forwards to `API_ORIGIN` so the session cookie stays on one origin |
| API + worker | Render web service `nibras-api` (Frankfurt, Free), image-backed | `.github/workflows/render-image.yml` pushes `docker.io/rfsbfbd/nebras-api:<sha>` and `latest`; `render-start.sh` runs migrations, the library pack, the admin bootstrap, then worker + uvicorn in one container |
| Database | Neon, project `nebras`, branch `production`, PostgreSQL 18.7 | `MSP_DATABASE_URL` |
| Keepalive | Cloudflare Worker (`infra/keepalive-worker`) and/or the `keepalive` workflow | `keepalive-worker.yml` deploys the Worker when a Workers-scoped token exists; the `keepalive` workflow only fires on the default branch |

### What `render-start.sh` does, in order

1. Waits for the database, runs `alembic upgrade head`.
2. Loads the library pack (the seven organ models, as drafts).
3. Creates the bootstrap admin from `MSP_ADMIN_PHONE` / `MSP_ADMIN_PASSWORD` if it does not exist.
4. Starts the worker in the background and uvicorn in the foreground, so the container dies with the API.

## Deploy gate (added 2026-12-09, extended the same day)

A push to `main` used to deploy whatever compiled. Both deploy workflows now verify first:

| Workflow | Gate job | Deploy job runs only if |
| --- | --- | --- |
| `.github/workflows/pages.yml` | `verify`: `npm ci`, `ng test --watch=false`, `ng build`, `node --test web/tests/bridge.test.mjs` | `verify` is green |
| `.github/workflows/render-image.yml` | `verify`: `pip install -e "backend[dev]"` then the full `pytest` suite on a real PostgreSQL | `verify` is green |

Both deploy jobs also carry `environment: production`, so a GitHub Environment with required reviewers turns them into a
human approval step without touching the workflow again.

**Two corrections made after the first version of this gate:**

1. **Neither workflow ran on a pull request.** Their triggers were `push` to `main` only, so their checks could never
   appear on a PR, and a branch protection rule that required them would have made every PR permanently unmergeable.
   Both now also trigger on `pull_request` to `main`, and their publish jobs carry `if: github.event_name !=
   'pull_request'`, so a PR verifies but never deploys. The `pull_request` trigger deliberately has **no `paths`
   filter**: a required check that is skipped because the PR did not touch `web/**` also blocks the merge. Actions
   minutes are free for a public repository, so verifying every PR costs nothing.
2. **Render auto-deploy stays on, by decision (2026-12-09).** It was briefly set to `false` and then reverted: the image
   is only built after the full backend suite passes in `api-image`, and `main` is gated by both deploy workflows, so an
   automatic deploy cannot ship an untested commit. A manual deploy step would add work for the owner without removing a
   real risk. Note that a blueprint change only takes effect on a Render Blueprint sync, which itself redeploys.

**What is still needed, and needs repository admin (محمد):**

1. Settings -> Branches -> branch protection rule for `main`:
   - Require a pull request before merging. **Required approvals: 0** unless a second person has write access. GitHub
     does not let anyone approve their own pull request, so requiring 1 approval with a single maintainer locks `main`
     for everybody. The gate that actually stops a bad merge is the required checks, not the approval.
   - Require status checks to pass: `ci / backend`, `ci / web`, `pages / verify`, `api-image / verify`.
   - Block force pushes.
2. Settings -> Environments -> `production` -> Required reviewers -> add محمد.
   **Leave "Prevent self-review" unchecked** while محمد is the only reviewer: with it checked, the person who triggered
   the deploy cannot approve it, and a solo maintainer could never get a deployment through. Only one required reviewer
   has to approve, so a second reviewer can be added later without blocking anything.
3. Nothing to do on Render: `autoDeploy` stays on by decision (see above).

None of the three can be done from the repository contents: a workflow file cannot grant itself a permission, and the
Render setting lives in Render's own database until the blueprint is synced. Until they are done, the in-repo gate still
stops a broken build from deploying, but a push to `main` by anyone with write access still deploys without review.

## ⚠ A merge to `main` is a production deploy

`pages.yml` and `render-image.yml` both trigger on a push to `main`. There is no approval gate and no staging
environment. Consequences:

- Never merge to `main` to "just get it in". A merge ships.
- A schema change ships with it. Roll the image back and the migration stays applied, so deploy schema changes on their
  own, separately from feature changes.
- Work that is not ready belongs on a branch. `audit/engineering-pass` (this audit's branch) is not merged.

## Before any deploy: checklist

| # | Check | Why |
| --- | --- | --- |
| 1 | A database backup exists and its restore was tested at least once | Neon Free keeps only a short point-in-time window; nothing else is scheduled |
| 2 | `MSP_TOMBSTONE_SECRET` is set (24+ random chars) | the app refuses to start without it in production. Verified present 2026-12-09; deliberately not rotated |
| 3 | `MSP_PROXY_SECRET` (Render) equals `PROXY_SECRET` (Pages) | without it the real client IP is lost and per-IP rate limits collapse onto the proxy. **Both set and verified on 2026-12-09** (`docs/SECURITY_AUDIT.md` section 6) |
| 4 | `MSP_SECRET_KEY` is set and known to the person who will rotate it | it encrypts stored provider keys; losing it loses them |
| 5 | AI provider configured, and the tier matches the data | free tier means the provider may use submitted content, so no real student data on it |
| 6 | `max_upload_mb` is at or below the edge limit (100 MB) | above it, uploads fail at Cloudflare with a non-app error. Now pinned by `EDGE_MAX_UPLOAD_MB` and a test |
| 7 | `whatsapp_number` is set in the admin console | the locked screen has no unlock link without it |
| 8 | `MSP_CORS_ORIGINS` lists exactly the real front-end origins | the same-origin login check uses it |
| 9 | `GET /api/ready` returns the schema revision you expect | proves the migration ran |
| 10 | The keepalive is running | a free Render instance sleeps after 15 idle minutes and the first request pays a ~20 s cold start |
| 11 | You know the previous green `api-image` commit sha | that is the rollback |
| 12 | You know the previous Pages deployment | roll back from the Pages dashboard: Deployments -> Rollback |

## Rolling back

1. **API**: set the Render service image to `docker.io/rfsbfbd/nebras-api:<previous sha>`, or re-run `api-image` on that
   commit and redeploy.
2. **Front end**: Pages dashboard -> Deployments -> pick the earlier deployment -> Rollback.
3. **Database**: migrations are forward-only in practice. A rollback of the image does not undo one. If a migration
   must be undone, write a new revision that reverses it and test it on a copy first.

## Health and readiness

- `GET /api/health` — liveness only (`{"ok":true}`). No database access, so it cannot fail because of Neon.
- `GET /api/ready` — runs `select 1` and reads `alembic_version`; 503 when the database is unreachable. This is the check
  that says "the schema is what the code expects".
- Render's health check path is `/api/health` (`render.yaml`).

## Free-tier limits that shape operations

- **Render Free**: 0.1 CPU / 512 MB, sleeps after 15 idle minutes, **ephemeral disk**, 750 instance-hours a month across
  free services. `MSP_MEDIA_DIR=/data/media` is that ephemeral disk: only in-flight uploads and audio live there, and
  everything permanent is in Postgres. That is why an ephemeral disk is survivable here, and why nothing durable may be
  added to it.
- **Cloudflare Pages Free**: 500 builds a month, 100,000 Function requests a day, **100 MB request body**.
- **Neon Free**: 100 CU-hours a month, 1 GB storage, compute suspends when the allowance is spent. The worker's idle poll
  is 900 s for this reason; new jobs arrive through the wake file.

## Known deployment risks (from `docs/ENGINEERING_AUDIT.md`)

D-02 upload ceiling vs edge (fixed in code) · D-03 ephemeral media disk · D-05 no backup or restore drill.
**Closed since this list was written:** D-01 (tombstone secret verified present) and S-06 (`MSP_PROXY_SECRET` set on both
sides and proven end to end - `docs/SECURITY_AUDIT.md` section 6), and CI no longer deploys on merge without a gate
(both deploy workflows verify first, and their publish jobs skip pull requests).
