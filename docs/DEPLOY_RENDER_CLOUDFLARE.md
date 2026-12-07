# Deploying «نبراس» on Cloudflare Pages (front) + Render (API)

Target setup: the Angular build on **Cloudflare Pages**, the FastAPI service and its worker on
**Render**, PostgreSQL on **Neon**, no paid plan until real students use it.

## Why it is built this way

- **One Render service, not two.** A job hands its uploaded file to the worker through
  `MSP_MEDIA_DIR` (`/data/media`). A Render persistent disk can be attached to exactly one service,
  and a Free instance is a single service with an ephemeral filesystem and no pre-deploy command,
  so `backend/render-start.sh` runs migrations, the library pack and the first admin, then keeps
  `app.jobs.worker` and uvicorn in the same container.
- **A Pages Function bridges /api.** The session cookie is `httpOnly; SameSite=Lax`. A browser on
  `<project>.pages.dev` calling `<service>.onrender.com` is a different site, so the cookie would
  never be sent and every request would be anonymous. `web/functions/api/[[path]].js` forwards
  `/api/*` to Render, so the browser only ever sees one origin. No application code changes.
- **The worker no longer polls every 2 seconds.** Each database poll wakes a scale-to-zero Postgres
  for about five minutes. On Neon Free (100 CU-hours a month per project) a 2-second poll keeps the
  compute awake around the clock: 0.25 CU × 730 h ≈ 182 CU-hours, and Neon suspends the project for
  the rest of the month once the allowance is gone. So `MSP_WORKER_POLL_SECONDS` (default 900) sets
  a long idle poll, and `app/jobs/wake.py` lets the API touch `<media>/.wake` right after it
  enqueues: a new job starts in about a second without any database polling. A failed job wakes the
  worker at its own retry time, so retries are not delayed either. The only thing that waits for the
  long poll is work created outside this process.
- **Everything permanent is in Postgres** (lecture text, study packs, note images, library assets),
  so the ephemeral disk only loses uploads that are still being converted when the service restarts.

## Environment variables (Render → Environment)

| Key | Secret | What it does | Who fills it |
| --- | --- | --- | --- |
| `MSP_DATABASE_URL` | yes | `postgresql+psycopg2://user:pass@host/db?sslmode=require` (Neon gives the plain `postgresql://` form; add the `+psycopg2` driver) | deployer, from the Neon console |
| `MSP_SECRET_KEY` | yes | 16+ chars; encrypts the AI provider keys and the VAPID private key. Must never change after the first boot, or stored provider keys can no longer be decrypted | deployer, generated |
| `MSP_SECURE_COOKIES` | no | `true` — required behind HTTPS | blueprint |
| `MSP_CORS_ORIGINS` | no | `https://<project>.pages.dev` (plus any custom domain), comma separated. Also used as the same-origin check on login/signup | deployer |
| `NIBRAS_CONTACT` | no | Email or site URL sent to Wikipedia in the User-Agent of the free web lookup | deployer |
| `MSP_ADMIN_PHONE` | no | Phone of the first admin (01XXXXXXXXX) | deployer |
| `MSP_ADMIN_PASSWORD` | yes | 12+ chars, used only while no admin exists | deployer, generated |
| `MSP_TRUST_PROXY` | no | `1` — the app reads the last `X-Forwarded-For` hop, which the Pages bridge sets from `CF-Connecting-IP`. Without it every request looks like it comes from Cloudflare, so one busy hour of logins trips the per-IP limit for everybody | blueprint |
| `MSP_TOMBSTONE_SECRET` | yes | 24+ random characters; HMAC key for the deleted-account tombstone. The app **refuses to start** in production (secure cookies) with the built-in default, so set it **before** deploying a build that contains the check | deployer, generated |
| `MSP_AI_TIER` | no | `free` | blueprint |
| `MSP_MEDIA_DIR` | no | `/data/media` | blueprint |
| `MSP_WORKER_POLL_SECONDS` | no | Idle poll in seconds, default `900` | blueprint |

AI provider keys (Gemini, Cloudflare Workers AI) are **not** environment variables: the admin adds
them in «إدارة الذكاء الاصطناعي», where they are encrypted with `MSP_SECRET_KEY`.

## Steps

1. **Neon**: create a project (region Frankfurt), copy the connection string, keep it for step 3.
2. **Render**: New → Blueprint → this repository (the `render.yaml` here) → fill the `sync: false`
   values. Region Frankfurt, plan Free. The first deploy runs the migrations and creates the admin.
3. **Cloudflare Pages**: Workers & Pages → Create → Pages → connect this repository.
   - Root directory `web`, build command `npm ci && npx ng build`, output `dist/web/browser`.
   - Environment variable `NODE_VERSION=22` and `API_ORIGIN=https://<service>.onrender.com`.
   - The `functions/` directory is picked up automatically; `_redirects` and `_headers` ship with
     the build (they are in `web/public`).
4. **Point the API back at the front**: set `MSP_CORS_ORIGINS` to the Pages URL, redeploy Render.
5. **Keep-alive**: deploy `infra/keepalive` (`wrangler deploy`), after setting `HEALTH_URL` in its
   `wrangler.toml` to the Render health URL. Cron every 10 minutes.
6. **First login**: open the Pages URL, sign in with the admin phone and `MSP_ADMIN_PASSWORD`,
   then set the WhatsApp unlock number in the admin console and add the AI keys.

## Limits that decide what happens next

- **Cloudflare Pages Free**: 500 builds a month, 25 MiB per file, 20,000 files, unlimited requests.
  Pages Functions count as Workers requests: 100,000 a day, 10 ms CPU per request (time spent
  waiting on the API does not count).
- **Cloudflare request body**: 100 MB maximum on the Free plan, for anything proxied through
  Cloudflare. The app defaults to 200 MB, so set `max_upload_mb` to about 90 in the admin console
  until the front and the API share one domain without Cloudflare in the path.
- **Render Free**: 0.1 CPU / 512 MB, 750 instance hours per workspace per month, sleeps after 15
  minutes without traffic, ephemeral disk, no persistent disk, no pre-deploy command, no second
  free service. 750 hours is about one always-on service for a 31-day month, so a second free
  service on the same workspace would not fit. Builds and 0.1 CPU make a long audio conversion
  slow; the queue retries a job that is cut by a restart.
- **Neon Free**: 100 CU-hours a month per project and 1 GB of storage, compute suspends when the
  allowance is spent until the next month. The database holds note images and library assets, so
  storage is the first limit a real class would hit. Fallback with no compute-hour cap: Supabase
  Free (500 MB, pauses after a week of inactivity — the worker prevents that).
- **Cheapest paid step up**: Render Starter web service $7/month (0.5 CPU / 512 MB) and a $0.25/GB
  disk; or Neon Launch / Supabase Pro when storage or compute becomes the limit.

## Rate limits behind the bridge

The browser only talks to the Pages origin, so every API request arrives from Cloudflare. The bridge sets
`X-Forwarded-For` from `CF-Connecting-IP` and overwrites any value the browser sent; `MSP_TRUST_PROXY=1` makes
the app read that hop. `render-start.sh` starts uvicorn with `--proxy-headers` and **no** `--forwarded-allow-ips`,
so a caller who reaches the Render URL directly cannot choose its own rate-limit key.

Known residual: the Render URL is public, so a direct caller can still rotate a forged `X-Forwarded-For` and get
a fresh per-IP bucket. The per-phone login limit (8 per 10 minutes) is unaffected. Closing it needs a shared
secret header between the bridge and the API, or an IP allowlist on a paid Render plan.

## Verifying a deployment

- `GET /api/health` returns `{"ok": true}` without touching the database.
- `GET /api/ready` returns the Alembic revision; it must match the head in `backend/migrations`.
- Upload a text file, wait for `ready`, then ask one question in a lecture chat.
- `docker compose -f docker-compose.yml -f docker-compose.prod.yml up` still works for local use;
  nothing in this change alters the Compose path.
