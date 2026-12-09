# Security audit — production state

Running record of security items that were checked against the live deployment, with the evidence and
the decision taken. The detailed hardening narrative for December 2026 lives in
[SECURITY_HARDENING_2026-12-08.md](SECURITY_HARDENING_2026-12-08.md); this file answers "what is true in
production right now" and "why we decided that".

## Real client IP behind the Pages bridge — P0 CLOSED (2026-12-09)

Before this change every student who reached the API through the Pages bridge shared one rate-limit key
(the socket peer, because a Worker subrequest hides the student's address from the API), so one busy hour
of logins could lock out innocent students and a single attacker could also bypass the per-IP limits by
hitting the public Render URL with their own `X-Forwarded-For`.

| Item | Status |
| --- | --- |
| Render `nibras-api` → `MSP_PROXY_SECRET` | ✅ set 2026-12-09, deploy live |
| Cloudflare Pages project `nebras` (`nebras-9d6.pages.dev`) → `PROXY_SECRET` | ✅ set 2026-12-09 (encrypted Secret, Production environment), redeployed |
| `MSP_TRUST_PROXY` on Render | ✅ `1` (the secret path is only read when trust-proxy is on) |

**Verification (2026-12-09, live production):**

- `GET /api/health` → 200 `{"ok":true}`; `GET /api/ready` → 200 `{"ready":true,"schema":"0038"}`.
  (The API paths are `/api/...`; there is no `/api/v1/...`.)
- **Direct call to the public Render URL, no valid secret:** 21 password-reset attempts, each with a
  different forged `X-Forwarded-For` / `x-nibras-client-ip` and a wrong secret → 429 from attempt 19.
  A direct caller cannot choose its own rate-limit key; all direct traffic lands in one bucket.
- **Through the bridge:** the same 21 attempts with different forged client-IP headers → 20 × 422, then
  429 on attempt 21. The bridge drops client-supplied claims and the bucket follows the real client IP.
- **Two real client IPs:** after the first address was throttled, one request from a second address
  returned 422, not 429 — each client gets its own key. This is the end-to-end proof that the secret pair
  is actually in use, not merely stored.
- A request carrying a client-supplied `CF-Connecting-IP` from outside is rejected by Cloudflare (403)
  before it reaches the app.

**Rollback:** remove `PROXY_SECRET` from the Pages project (or `MSP_PROXY_SECRET` from Render). The
previous behaviour returns on the next request; no data is touched.

## `MSP_TOMBSTONE_SECRET` — VERIFIED PRESENT (not an open blocker)

The variable was already set on `nibras-api` before 2026-12-09. The service runs with
`MSP_SECURE_COOKIES=true`, and `check_production_secrets` refuses to start in that mode unless
`MSP_TOMBSTONE_SECRET` is set to something other than the public default and at least 24 characters long —
so a live service proves the stored value is valid.

Deliberately **not rotated**: the value is the HMAC key for deleted-account tombstones, so changing it
would invalidate the tombstones already written.

## Accepted risk — the proxy secret was shown in the Cloudflare form before saving (2026-12-09)

The dashboard's "Add variable" form renders the value in plain text until it is saved (afterwards it shows
"Value encrypted"). While adding `PROXY_SECRET`, the value was therefore visible on screen and it appeared
in the agent's own internal session log. It did not go into any report, any repository file, or the
network, and the stored copy on the project is encrypted.

**Decision (2026-12-09, product owner): no rotation.** Rotating means changing the value in two places
(Render + Pages) with a coordinated redeploy, which is a bigger risk than the exposure itself. Revisit if
that session log is ever shared outside the account.
