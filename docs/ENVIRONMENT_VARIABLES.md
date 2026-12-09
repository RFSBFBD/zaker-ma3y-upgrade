# Environment variables

Every setting the app reads from the environment, what it does, and whether it is required.
**No value in this file is real.** Secrets live in the Render dashboard and in `.env` on a developer machine,
never in git (the repository is public as of 2026-12-09).

How configuration is loaded: `backend/app/core/config.py` (`Settings`, prefix `MSP_`, `.env` supported, extra keys
ignored). Runtime-tunable settings (quotas, caps, upload size, WhatsApp number, AI routes) are **not** environment
variables: they live in the `settings` table and are edited in the admin console.

## Required in production

| Variable | What it does | Notes |
| --- | --- | --- |
| `MSP_DATABASE_URL` | SQLAlchemy URL of the PostgreSQL database | Required. Neon in production, the `db` service in Docker |
| `MSP_SECRET_KEY` | Key used to encrypt provider API keys stored from the admin console | Required. Rotating it makes every stored provider key unreadable: re-enter them after a rotation |
| `MSP_TOMBSTONE_SECRET` | HMAC key for deleted-account tombstones (phone hashes) | Required in production: with `MSP_SECURE_COOKIES=true` the app **refuses to start** while this is the built-in default or shorter than 24 characters (`check_production_secrets`) |
| `MSP_CORS_ORIGINS` | Comma-separated list of allowed origins | Required. `https://nebras-9d6.pages.dev` in production; the same-origin login check uses it too |
| `MSP_ADMIN_PHONE` | Phone of the bootstrap admin account | Required for `render-start.sh` to create the admin |
| `MSP_ADMIN_PASSWORD` | Password for that bootstrap admin | Required at first start only; it is written as an argon2 hash |
| `MSP_PROXY_SECRET` | Shared secret the Pages bridge sends with the real client IP (`x-nibras-proxy-secret` + `x-nibras-client-ip`) | **Effectively required in production.** Without it the bridge's IP header is ignored and the per-IP rate limits fall back to the socket peer, which behind Render's proxy is not the student. See "Open gap" below |
| `POSTGRES_PASSWORD` | Docker Compose only: password for the local `db` service | Not read by the app itself |

## Optional, with the effect of leaving them out

| Variable | Default | Effect when absent |
| --- | --- | --- |
| `MSP_SECURE_COOKIES` | `false` | Cookies without `Secure`, and the production secret check is skipped. **Must be `true` in production** |
| `MSP_TRUST_PROXY` | `false` | The bridge / `CF-Connecting-IP` / `X-Forwarded-For` paths in `client_ip` are not used at all |
| `MSP_TRUSTED_PROXY_CIDRS` | Cloudflare ranges + loopback + RFC1918 | Which socket peers may supply a forwarded IP. Only consulted when `MSP_TRUST_PROXY` is on |
| `MSP_MEDIA_DIR` | `data/media` | Where in-flight uploads and audio are spooled. On Render this is `/data/media`, an **ephemeral** disk |
| `MSP_AI_PROVIDER` | `gemini` | `cloudflare` switches the adapter |
| `MSP_GEMINI_API_KEY` | empty | No key: `capabilities.ai` is false and every AI feature says "AI not connected". Keys can also be added in the admin console (encrypted with `MSP_SECRET_KEY`) |
| `MSP_GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model name for the Gemini adapter |
| `MSP_CLOUDFLARE_API_TOKEN` | empty | Required only for the Cloudflare AI adapter |
| `MSP_CLOUDFLARE_ACCOUNT_ID` | empty | Same |
| `MSP_CLOUDFLARE_MODEL` | `@cf/openai/gpt-oss-120b` | Same |
| `OPENROUTER_API_KEY` | empty | Read directly by the OpenRouter adapter. One key, many vendors. Also settable from the admin console |
| `OPENROUTER_MODELS` | empty (falls back to the `ai_openrouter_models` setting) | Model order for OpenRouter |
| `MSP_AI_TIER` | `free` | `free` means the provider may use submitted content to improve its products, so no real student data. `paid` is a deliberate decision, not a switch |
| `MSP_WORKER_POLL_SECONDS` | `900` | How long the worker waits between idle polls. Short values keep a scale-to-zero Postgres awake and burn its allowance |
| `MSP_WORKER_WAKE_FILE` | inside the media directory | The file the API touches so the worker starts a job immediately instead of waiting for the poll |
| `MSP_INLINE_JOBS` | `1` | `0` makes the API never run a job inline (tests use this) |
| `MSP_INLINE_WAIT_SECONDS` | built-in default | How long an inline run may block a request before the job is left to the worker |
| `MSP_INTERNAL_KEY` | empty | Shared key for the `/api/internal/*` routes used by the keepalive worker |
| `MSP_ENABLE_DOCS` | off | `1` exposes `/api/docs` and `/api/openapi.json`. Off in production |
| `MSP_WEB_DIST` | `web/dist/web/browser` | Where FastAPI looks for the built frontend when it serves the SPA itself |

## Front end and edge

| Variable | Where | What it does |
| --- | --- | --- |
| `API_ORIGIN` | Cloudflare Pages, build/runtime env for `web/functions/api/[[path]].js` | Where the `/api` bridge forwards. Without it the bridge has nowhere to go |
| `PROXY_SECRET` | Cloudflare Pages env | Sent as `x-nibris-proxy-secret`-style header (see the function) and must equal `MSP_PROXY_SECRET` on the API |
| `NIBRAS_CONTACT` | Render | Contact address shown to students. Not a secret |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | GitHub Actions | Pages deploy. Pages-scoped token; cannot deploy a Worker |
| `CLOUDFLARE_WORKERS_TOKEN` | GitHub Actions | Optional, Workers-scoped token for the keepalive worker. The workflow skips green when it is absent |
| `NIBRAS_INTERNAL_KEY` | GitHub Actions | Stored as the keepalive Worker secret; must match `MSP_INTERNAL_KEY` on the API |

## `MSP_PROXY_SECRET`: set on both sides (closed 2026-12-09)

`render.yaml` sets `MSP_TRUST_PROXY: "1"` and describes the bridge as the source of the client IP. The blueprint still
does not declare `MSP_PROXY_SECRET`, on purpose: the value is set in the Render dashboard with `sync: false`, like every
other secret here, so it never enters a public repository.

**Status: closed 2026-12-09.** `MSP_PROXY_SECRET` is set on `nibras-api` and the matching `PROXY_SECRET` is set on the
Pages project `nebras`; the bridge was then proven end to end (a direct caller cannot choose its rate-limit key, the
bridge ignores forged client-IP headers, and two real client addresses get two separate buckets). The measurements are
in `docs/SECURITY_AUDIT.md` section 6.

If either side is ever removed, `client_ip()` ignores the bridge header (it requires the secret to match) and falls back
to the socket peer, which behind Render is Render's own proxy, not the student - so every student would share one
rate-limit key. Both values must be changed together, never one alone.

## Rules

- Never commit a real value. `.env` is git-ignored; the repository is public.
- Never print a value into a log, an error message or an API response. The app reports whether a key is *set*
  (`capabilities`), never what it is.
- A key added in the admin console is stored encrypted with `MSP_SECRET_KEY` and is the only copy the app uses; the
  environment is read first, the console value second.
