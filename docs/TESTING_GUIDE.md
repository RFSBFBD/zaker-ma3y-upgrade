# Testing guide

Every command here was run on 2026-12-09 at commit `2c619d0` with the results quoted. If a number changes, the
document is wrong and should be corrected with the new command and its output.

## Backend

```bash
cd backend
pip install -e ".[dev]"          # ~20 s; installs pytest and pgserver (a real PostgreSQL, no Docker needed)
python -m pytest -q               # full suite
python -m pytest -q tests/test_upload_limits.py     # one file
```

Result on 2026-12-09: **909 collected, 902 passed, 7 skipped, 0 failed**, about 6.5 minutes serial.
The 7 skips are deliberate and named in `tests/test_security_sweep.py` (routes that are public by design, and the
internal-key path that another file covers).

What the suite covers: auth and sessions, tenant isolation (a full route sweep), uploads and quotas, the queue and
worker, agent runs and budget, the AI router and failover, admin and AI-admin APIs, notes, library, knowledge seeding,
and `test_zz_alembic.py`, which applies every migration to an empty database and checks the models match.

What it does **not** cover: any real AI provider (everything runs against `FakeProvider` in `tests/conftest.py`), a
real browser, a real phone, load, or restore from backup.

Notes:

- `tests/conftest.py` starts PostgreSQL once per session and recreates the schema **per test**. That is most of the
  6.5 minutes and is roadmap item C1.
- One command in this environment is capped at about 120 seconds, so the suite is run in chunks of test files when
  working through an agent. Locally or in CI, run it in one go.
- `MSP_INLINE_JOBS=0` is set for every test: jobs never start threads behind a test's back.

## Frontend

```bash
cd web
npm ci                    # ~16 s
npx ng test --watch=false  # component tests through vitest
npx ng build               # production build
```

Result on 2026-12-09: **22 files, 178 tests, all passed** in about 5 s; build green in about 13 s with one warning
(the `landing.ts` component CSS is 12.93 kB against a 12 kB budget).

There is **no end-to-end test suite** (roadmap C2). Nothing today drives the real app in a browser.

## Visual checks in a headless browser

The workspace can run Chromium headless with working WebGL, so a screen can be checked without a cloud browser:

```bash
cd web
npm i -D playwright && npx playwright install chromium     # 125 MB, ~10 s
node your-script.mjs
```

Launch flags that make WebGL work on a machine with no GPU:

```js
chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--no-sandbox'] })
// reported: WebGL 2.0 (OpenGL ES 3.0 Chromium) on ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))
```

To render a screen that normally needs a signed-in student, serve `dist/web/browser` with a static server that falls
back to `index.html`, and stub the API from the test itself:

```js
await page.route('**/api/**', r => r.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"unauthenticated"}' }));
```

The app's boot handles a 401 by clearing the session and marking itself ready, so any unguarded screen renders. For a
screen behind a guard, add a temporary harness component and route, screenshot it, then delete both again before
committing. That is exactly how the 3D viewer was verified in this pass (`/downloads/viewer-shots/`).

## Container smoke test

```bash
./scripts/smoke.sh    # needs Docker
```

**Not run in this pass** (no Docker in the environment). CI runs it as the `containers` job.

## CI

`.github/workflows/ci.yml` runs three jobs on every push: `backend` (`pytest`), `web` (`ng test`, `ng build`, plus
`node --test web/tests/bridge.test.mjs` for the Pages Function), and `containers` (`scripts/smoke.sh`, after the first
two pass).

Two other workflows deploy rather than test: `pages.yml` (Cloudflare Pages) and `render-image.yml` (Docker Hub image).
Both trigger on a push to `main`, which means **a merge to `main` is a production deploy**.

## Rules this project follows for tests

1. A test that is skipped has a written reason next to it. Nothing is skipped to make a run green.
2. A passing test is never taken as evidence of AI answer quality; the only automatic check on generated content is
   lexical overlap with the cited source (`docs/ARCHITECTURE.md`, "Weak grounding checks").
3. Anything that needs a secret, a real phone, a provider key or Docker is reported as **not run**, not as passed.
4. No test touches real student data. Every fixture creates its own account with a made-up phone.
