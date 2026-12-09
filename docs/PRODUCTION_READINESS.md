# Production readiness

Date: 2026-12-09. This is an honest assessment, not a certificate. Every claim points at a file, a command or a test run
in this repository; everything else is marked as not verified.

## Verdict

**Not ready for real students yet.** The application itself is in better shape than the infrastructure under it: the
backend suite passes (902 passed, 7 skipped), the frontend builds and its tests pass (178), the upload pipeline, queue,
tenant isolation and admin paths are tested, and the security controls in code are sound. What blocks launch is
operational, not functional:

1. two production secrets are unconfirmed or unset (`MSP_TOMBSTONE_SECRET`, `MSP_PROXY_SECRET`);
2. there is no backup and no restore has ever been run against the real database;
3. there is no end-to-end test of a real user flow in a browser;
4. no AI feature has been exercised against a real provider from this build;
5. merging to `main` deploys with no gate.

None of those is a code defect. All of them are things a student would eventually feel.

## What is verified

| Area | Evidence |
| --- | --- |
| Backend tests | 909 collected, 902 passed, 7 skipped, 0 failed on a real PostgreSQL (pgserver), `pip install -e ".[dev]"` |
| Frontend tests | 22 files, 178 tests passed |
| Frontend build | `ng build` succeeds in ~13 s; one warning (a component CSS budget) |
| Migrations | `tests/test_zz_alembic.py`: upgrade from empty to head, no drift between migrations and models |
| Tenant isolation | `tests/test_security_sweep.py`: every route swept with a second account |
| Upload and storage | spooling, dedupe, quotas, purge, deletion propagation — tested; the restore drill below |
| Restore drill | `scripts/restore_drill.sh` run against a real PostgreSQL 16 with the full schema: dump -> scratch database -> restore -> row counts matched on 13 tables -> cleanup. **PASSED** on 2026-12-09 |
| 3D viewer | driven in headless Chromium at a phone viewport: load, rotate, zoom, reset, and three close/reopen cycles with no leaked canvas and no page errors |

## What is not verified (and must not be claimed)

| Item | Why |
| --- | --- |
| The live deployment | not touched in this pass. `docs/PRODUCTION_STATE.md` describes 2026-12-07 and says what was not checked |
| Any real AI answer | no provider key in this environment; every AI test uses the scripted `FakeProvider` |
| A real phone | no number, no WhatsApp delivery |
| Docker / container smoke | no Docker available here |
| Load, concurrency at scale, memory under real traffic | no harness, no measurement |
| Neon backup behaviour on the current plan | not inspected; no schedule is configured |

## Backup and recovery, constrained to what is available without new spending

The database is Neon on the Free plan and محمد is not paying for anything extra. The plan has to work with that.

**Today, with no money spent:**

- Neon keeps a short point-in-time history on the Free plan. Treat it as a safety net for the last few hours, not as a
  backup: it is not something to rely on for a week-old restore, and its exact retention must be read from the Neon
  console rather than assumed.
- A dump can be taken at any time with the tooling that is already here: `scripts/restore_drill.sh` proves a dump
  restores, and the same `pg_dump` line produces the file. A dump is only a backup if it is stored somewhere other than
  the machine that made it, and today there is no such place configured.
- The front end is fully reproducible from git, and the API image is tagged per commit on Docker Hub, so the deployable
  artifacts are recoverable even if Render or Pages is lost. **The database is the only irreplaceable thing.**

**RPO / RTO that the current setup can honestly promise:**

| | Now (Free, no schedule) | After the minimum work below |
| --- | --- | --- |
| RPO (data you can lose) | up to the Neon history window, unverified | 24 hours |
| RTO (time to be back) | unknown; never rehearsed | about 1 hour, rehearsed once |

**The minimum work that makes those numbers real (roadmap A4):**

1. A daily `pg_dump` run from a scheduled job (GitHub Actions on a cron is free for a public repository), writing the
   dump to storage that is not the API host.
2. Retention: 7 daily + 4 weekly. Delete older automatically.
3. Run `scripts/restore_drill.sh` against a scratch copy once a month, and record the result in this file. A backup that
   has never been restored is a hope.
4. Keep the last 30 days of the Docker image tags, so the API that matches an old dump still exists.

**Paid options, listed separately because they cost money and are not approved:**

| Option | What it buys | Cost |
| --- | --- | --- |
| Neon paid plan | longer point-in-time restore, more storage, no compute suspension | price on Neon's pricing page; **not quoted here because it was not checked** |
| Object storage for the dumps (S3/R2/B2) | off-site copy with lifecycle rules | a few dollars a month at this data size; **not quoted, not checked** |
| A second Render instance (staging) | a place to rehearse a deploy and a restore | one more free-tier service or a paid instance |

Nothing above has been bought or configured. They are decisions for محمد, not engineering steps.

## Launch checklist (ordered)

| # | Item | Owner | State |
| --- | --- | --- | --- |
| 1 | `MSP_TOMBSTONE_SECRET` set on Render (24+ chars) | محمد / another agent | in progress by another agent |
| 2 | `MSP_PROXY_SECRET` on Render equals `PROXY_SECRET` on Pages | محمد / another agent | in progress by another agent |
| 3 | `whatsapp_number` set in the admin console | محمد | open |
| 4 | Upload ceiling at 100 MB (code default now pinned; the live setting is a row in `settings`) | admin console | code done, live value unverified |
| 5 | AI provider key, with the free tier kept away from real student data | محمد | decided: free allowed, real data on paid only |
| 6 | A backup schedule plus one rehearsed restore | engineering | **not done** |
| 7 | One real end-to-end run in a browser (signup -> upload -> summary -> Q&A) | engineering | **not done** (no API key, no browser suite) |
| 8 | A staging deploy and a rollback rehearsal | engineering | **not done** |
| 9 | Monitoring: something that tells a human the API is down besides a student complaining | engineering | **not done** (the keepalive only pings health) |
| 10 | Confirm that merging to `main` deploying to production is still intended | محمد | open |

## The honest one-paragraph summary

The code is ready enough to put in front of a small number of students on a free tier, provided the two secrets are set
and someone watches the first week. It is not ready to be trusted with data nobody can lose: there is no backup, no
restore has ever been run against the real database, and a merge ships. Fix the three operational items, run one real
end-to-end flow with a real key, and rehearse one restore, then this becomes a fair "ready".
