# Security audit

Date: 2026-12-09, commit `2c619d0` (main) read on branch `audit/engineering-pass`.
Companion documents: `docs/ENGINEERING_AUDIT.md` (defect IDs referenced below), `docs/ENVIRONMENT_VARIABLES.md`,
`docs/SECURITY_HARDENING_2026-12-08.md` (the previous hardening pass and its reasoning).

How this was produced: reading the code paths that decide access, plus the automated sweeps that already exist in the
suite. Sections 1-5 and 7 come from that reading. **No external penetration test was run.** Section 6 is different: it
records a live verification of the two P0 items against the running deployment, carried out by a second pass on the same
day and merged in here unchanged in substance - it is the only part of this document based on production traffic.
Everything marked VERIFIED in sections 1-5 points at a test that passed in this pass (backend 902 passed / 7 skipped /
0 failed).

## 1. Authentication

| Control | Status | Evidence |
| --- | --- | --- |
| Passwords hashed with argon2id (library defaults), constant-time verification even for unknown phones | VERIFIED | `core/security.py:verify_password` verifies against a dummy hash so timing does not reveal whether a phone exists |
| Password policy rejects the student's own phone number, all-digits, and fewer than 4 distinct characters | VERIFIED | `test_signup_phone_rules.py` (4 tests) |
| Phone normalisation accepts Arabic-Indic digits and `+20` / `0020` / `20` prefixes | VERIFIED | `core/security.py:normalize_phone`, covered by signup tests |
| Session token: 32 random bytes, only its SHA-256 stored | VERIFIED | `core/security.py:new_token`, `identity/service.py` |
| Session cookie: `httpOnly`, `SameSite=Lax`, `Secure` when `MSP_SECURE_COOKIES=true` | VERIFIED by code; the live flag is a deployment fact (production sets it to `true`) | `api/auth.py` |
| CSRF token on every unsafe verb, compared with `hmac.compare_digest` | VERIFIED | `api/deps.py:current`, swept by `test_security_sweep.py` |
| Same-origin check on login and signup (no session exists yet) | VERIFIED | `api/deps.py:check_origin` |
| Account lock after repeated failures, and never locked without a WhatsApp number to send the student to | VERIFIED | `test_account_lock.py`, commit `a0bc17e` |
| Rate limits on login, signup, upload and ask, in Postgres | VERIFIED | `core/security.py:rate_limit`, `test_bridge_rate_limit.py` |

## 2. Authorisation and tenant isolation

| Control | Status | Evidence |
| --- | --- | --- |
| Every lecture, note and library route checks ownership | VERIFIED | `test_security_sweep.py` sweeps all routes with a second account and expects 403/404 |
| Admin routes behind `admin_user` | VERIFIED | same sweep; `test_admin_api.py` |
| Internal routes require the shared internal key, not a session | VERIFIED | `test_security_sweep.py` (the skip note names where it is covered) |
| The AI agent cannot exceed the student's own permissions | VERIFIED by construction | `orchestration/agent.py` chooses plans and tools in code, and every tool reads through the student's own session; model output can never select a tool |

## 3. Injection and untrusted content

| Control | Status |
| --- | --- |
| SQL: SQLAlchemy expressions everywhere; no string-built SQL with user input. The only raw statements are `SELECT pg_advisory_xact_lock(:k)` and `select 1`/`alembic_version`, all parameterised | VERIFIED by reading |
| XSS: model output is validated with pydantic and rendered as plain text; the content map is drawn by our own code; Angular escapes interpolation by default; no `innerHTML` on model output | VERIFIED by reading; `web/src/app` contains no `bypassSecurityTrust` |
| CSRF: token header on unsafe verbs (above) | VERIFIED |
| SSRF: admin-configured provider URLs pass `core/netguard.py`, which rejects private, loopback, link-local, multicast, reserved, CGNAT and `.internal`/`.local` names, and resolves DNS before allowing | VERIFIED by reading |
| Prompt injection: nonce-delimited content blocks, a fixed guard paragraph in every system prompt, an output gate that refuses leaked instructions, invented links or remote embeds | VERIFIED (`core/untrusted.py`), with the honest caveat in its docstring that it is mitigation, not proof |
| Path traversal: uploads are written as `sha256[:16]-<id>.bin`, never the student's filename; the SPA fallback resolves and checks the path is inside `dist` | VERIFIED by reading |

## 4. Transport and headers

| Control | Status |
| --- | --- |
| `X-Content-Type-Options`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY` on every API response; HSTS when secure cookies are on | VERIFIED (`main.py` middleware) |
| `Cache-Control: no-store` on `/api/*` so the CSRF token and account data are never cached | VERIFIED |
| CSP and headers on the nginx-served build | VERIFIED by reading `web/nginx.conf`; the production path is the Pages Function, whose headers are set in `web/public/_headers` |
| API docs off unless `MSP_ENABLE_DOCS=1` | VERIFIED |
| CORS limited to the configured origins, with credentials | VERIFIED; the live origin set is a deployment fact |

## 5. Secrets and privacy

| Control | Status |
| --- | --- |
| No secret in git, in an image, or in the frontend bundle | VERIFIED by reading `.env.example`, the Dockerfiles, the workflows, and by grepping the built bundle for key-shaped strings; the repository is public as of 2026-12-09 |
| Provider keys stored from the admin console are encrypted with `MSP_SECRET_KEY` | VERIFIED by reading `core/secrets.py` |
| Production refuses to boot with the public default tombstone secret or one shorter than 24 characters | VERIFIED (`test_config_guards.py`, 4 tests, added in this pass) |
| Logs never carry lecture content; admin traces show tool, status, cost and timing only | VERIFIED by reading `api/ai_admin.py` and `core/errorlog.py` |
| Deleting a lecture removes its text, pack, chat, cache, mastery and quiz rows and keeps an audit row without content | VERIFIED (`lectures/storage.py:delete_lecture`) |
| Account deletion writes a tombstone; the phone hash is keyed with `MSP_TOMBSTONE_SECRET` | VERIFIED in code, and **VERIFIED present in production** (section 6: the live service could not boot with `MSP_SECURE_COOKIES=true` unless the value were set and valid) |
| Free AI tier means the provider may use submitted content; the app labels the tier and the docs forbid real student data on it | VERIFIED as a documented policy; enforcing it is a process decision |

## 6. Live verification of the P0 items (2026-12-09, production)

Recorded by the pass that closed them.

### Real client IP behind the Pages bridge - P0 CLOSED

Before this change every student who reached the API through the Pages bridge shared one rate-limit key (the socket
peer, because a Worker subrequest hides the student's address from the API), so one busy hour of logins could lock out
innocent students, and a single attacker could also bypass the per-IP limits by hitting the public Render URL with their
own `X-Forwarded-For`.

| Item | Status |
| --- | --- |
| Render `nibras-api` -> `MSP_PROXY_SECRET` | set 2026-12-09, deploy live |
| Cloudflare Pages project `nebras` (`nebras-9d6.pages.dev`) -> `PROXY_SECRET` | set 2026-12-09 (encrypted Secret, Production environment), redeployed |
| `MSP_TRUST_PROXY` on Render | `1` (the secret path is only read when trust-proxy is on) |

**Verification (2026-12-09, live production):**

- `GET /api/health` -> 200 `{"ok":true}`; `GET /api/ready` -> 200 `{"ready":true,"schema":"0038"}`. (The API paths are
  `/api/...`; there is no `/api/v1/...`.)
- **Direct call to the public Render URL, no valid secret:** 21 password-reset attempts, each with a different forged
  `X-Forwarded-For` / `x-nibras-client-ip` and a wrong secret -> 429 from attempt 19. A direct caller cannot choose its
  own rate-limit key; all direct traffic lands in one bucket.
- **Through the bridge:** the same 21 attempts with different forged client-IP headers -> 20 x 422, then 429 on attempt
  21. The bridge drops client-supplied claims and the bucket follows the real client IP.
- **Two real client IPs:** after the first address was throttled, one request from a second address returned 422, not
  429 - each client gets its own key. This is the end-to-end proof that the secret pair is actually in use, not merely
  stored.
- A request carrying a client-supplied `CF-Connecting-IP` from outside is rejected by Cloudflare (403) before it reaches
  the app.

**Rollback:** remove `PROXY_SECRET` from the Pages project (or `MSP_PROXY_SECRET` from Render). The previous behaviour
returns on the next request; no data is touched.

### `MSP_TOMBSTONE_SECRET` - VERIFIED PRESENT (not an open blocker)

The variable was already set on `nibras-api` before 2026-12-09. The service runs with `MSP_SECURE_COOKIES=true`, and
`check_production_secrets` refuses to start in that mode unless `MSP_TOMBSTONE_SECRET` is set to something other than the
public default and at least 24 characters long, so a live service proves the stored value is valid.

Deliberately **not rotated**: the value is the HMAC key for deleted-account tombstones, so changing it would invalidate
the tombstones already written.

### Accepted risk - the proxy secret was visible in the Cloudflare form before saving (2026-12-09)

The dashboard's "Add variable" form renders the value in plain text until it is saved (afterwards it shows "Value
encrypted"). While adding `PROXY_SECRET`, the value was therefore visible on screen and it appeared in the agent's own
internal session log. It did not go into any report, any repository file, or the network, and the stored copy on the
project is encrypted.

**Decision (2026-12-09, product owner): no rotation.** Rotating means changing the value in two places (Render + Pages)
with a coordinated redeploy, which is a bigger risk than the exposure itself. Revisit if that session log is ever shared
outside the account.

## 7. Open findings

| ID | Finding | Severity | Status |
| --- | --- | --- | --- |
| S-01 | `MSP_TOMBSTONE_SECRET` not confirmed set on the live Render service | S1 | **CLOSED 2026-12-09** - verified present, and deliberately not rotated (section 6) |
| S-06 | `MSP_PROXY_SECRET` is absent from `render.yaml` and from the documented live env, so the secret-signed bridge header may be inactive and every student could share one rate-limit key | S1 | **CLOSED 2026-12-09** - `MSP_PROXY_SECRET` (Render) and `PROXY_SECRET` (Pages) are set and the bridge was proven end to end (section 6). It stays out of `render.yaml` on purpose: the value lives in the dashboard with `sync: false` |
| S-02 | No dependency vulnerability gate in CI (`pip-audit`, `npm audit`) | S2 | **CLOSED 2026-12-09** — `ci / audit` runs both on every push. See section 9 |
| S-03 | No documented rotation procedure for `MSP_SECRET_KEY` (rotating it silently breaks every stored provider key) | S2 | OPEN — roadmap A5 |
| S-07 | No external penetration test; no CSP report-only trial against the real Pages origin | S2 | NOT VERIFIED |
| S-08 | Rate limits are Postgres rows; correct for one API process, unverified with several | S3 | OPEN — needs a decision before scaling |
| S-09 | No security review of the WhatsApp/phone verification flow against real delivery | S2 | NOT VERIFIED (no phone, no provider) |
| S-10 | No automated secret scan of the repository history, which became public on 2026-12-09 | S2 | OPEN |

## 9. Dependency audit in CI (added 2026-12-09)

The `audit` job in `.github/workflows/ci.yml` runs on every push and fails the build on a finding.

- **Backend**: a clean virtualenv with `pip`/`setuptools`/`wheel` upgraded, then the runtime dependencies installed
  from `backend/pyproject.toml` (the same set the image ships), frozen to a requirements file, and audited with
  `pip-audit --strict`. The auditor lives in a **second** virtualenv on purpose: `pip-audit` pulls in `CacheControl`,
  which pulls in `filelock`, and auditing an environment that contains the auditor reports the auditor's own packages.
  The first version of this job did exactly that and produced 44 findings for `filelock` alone, none of them the app's.
- **Front end**: `npm audit --omit=dev --audit-level=high`, which ignores dev-only tooling that never reaches a student.

Result on 2026-12-09: **57 runtime packages, no known vulnerabilities; front end, zero vulnerabilities.** Two real
findings came out of the exercise and both were tooling, not app code: the venv's bundled `setuptools` was 59.6.0 (fixed
by upgrading it in the job) and `filelock` was the auditor's own dependency.

## 8. What a future pass must test externally

1. A real penetration test of the Pages bridge and the Render origin, including whether the API is reachable directly
   and what that allows.
2. The phone-verification and account-unlock flow with a real number.
3. Upload abuse: many concurrent large uploads from one account, and a body just over the edge limit.
4. Prompt-injection attempts through an uploaded PDF and through a lecture transcript, checking the output gate logs.
5. Secret scanning of the public repository history (it became public on 2026-12-09; history may contain old values).
