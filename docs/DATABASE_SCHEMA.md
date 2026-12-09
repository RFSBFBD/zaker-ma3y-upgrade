# Database schema

PostgreSQL 16 (the live deployment runs Neon PostgreSQL 18.7). SQLAlchemy 2 declarative models live in one module,
`backend/app/models.py` (616 lines, 41 tables), and Alembic migrations live in `backend/migrations/versions/`
(38 revisions). This file is a map, not a replacement for the code: the model is the source of truth.

Schema revision is reported by `GET /api/ready` (`{"ready":true,"schema":"0038"}`).

## Rules this schema follows

1. **Forward-only migrations.** A new revision is added; an applied one is never edited, because that makes two
   environments disagree. `tests/test_zz_alembic.py` upgrades an empty database to head and fails on any drift between
   the migrations and the models.
2. **Tenant column on every student-owned row.** `user_id` is on every table that holds student data, and every API
   route filters by it. `tests/test_security_sweep.py` proves a second account cannot reach the first account's rows.
3. **Derived data counts, originals do not.** Uploaded originals are deleted after conversion; the extracted text and
   the study pack live in the database and count against the quota (`lectures.md_bytes`, `lectures.pack_bytes`).
4. **Deletion is scoped and recorded.** Deleting a lecture removes its dependants and writes an `audit_log` row with no
   content in it. Account deletion writes a tombstone keyed with `MSP_TOMBSTONE_SECRET`.
5. **Runtime settings are rows, not environment.** `settings` holds the tunable values the admin console edits
   (quotas, caps, upload size, WhatsApp number, AI routes), so changing them needs no deploy.

## Tables by area

### Identity and access
| Table | Holds | Notes |
| --- | --- | --- |
| `users` | account, academic profile, role, quota, trial state, deletion tombstone | argon2id password hash; phone unique; `role` is `student` or `admin` |
| `sessions` | one row per signed-in device | stores a SHA-256 of the token, never the token; carries the CSRF token |
| `password_resets` | single-use reset tokens | hashed, expiring |
| `rate_events` | sliding-window rate-limit events | keyed by a rate-limit key (client IP, phone); pruned by the limiter itself |
| `audit_log` | who did what | no lecture content |
| `error_log` | failures shown to the admin | technical reason only |

### Study content
| Table | Holds | Notes |
| --- | --- | --- |
| `subjects` | a student's subjects | trial limits the count |
| `lectures` | one lecture: `transcript` (the extracted Markdown), `pack` (JSONB study pack), `seg_vecs` (float32 segment embeddings for hybrid retrieval), sizes, status, error | `md_bytes + pack_bytes` is the quota; `seg_vecs` is the largest single column per lecture (~61 KB for 40 segments x 384 floats) and appears in every dump |
| `uploads` | an upload attempt: hash, size, mime, temp path, status, retention | content-addressed dedupe per account; `temp_path` is cleared when the original is deleted |
| `chat_threads`, `chat_messages` | the student's conversation about a lecture | deleted with the lecture |
| `notes`, `note_images`, `exam_refs` | the notebook, its images and past-exam references | note images count toward quota |
| `mastery`, `quiz_items` | topic knowledge state and generated questions | deleted with the lecture |
| `flashcards`, `flashcard_reviews` | FSRS scheduling state | `fsrs` library |
| `study_events`, `study_tasks`, `subject_exams` | planner and progress | self-marked progress is self-assessment |

### AI and cost
| Table | Holds | Notes |
| --- | --- | --- |
| `agent_runs`, `agent_steps` | a bounded agent run and each checkpointed step | tool, status, cost, timing; no lecture content in the trace |
| `usage_ledger` | every model call: tokens, cost, provider | the billing audit; rows stay after a lecture is deleted |
| `ai_cache` | cached answers per lecture | deleted with the lecture |
| `ai_providers`, `ai_routes`, `ai_call_log` | provider keys (encrypted), routing, call log | keys encrypted with `MSP_SECRET_KEY` |
| `qa_cache`, `qa_feedback`, `shared_answers` | reviewed Q&A and feedback | only admin-reviewed answers are shown |

### Knowledge layer
| Table | Holds | Notes |
| --- | --- | --- |
| `medical_sources` | a licensed reference, its licence, credit line and review state | drafts are not quotable; NC/ND licences refused |
| `medical_chunks` | chunked source text used for retrieval | carries the source id for citation |

### Library, jobs, settings, notifications
| Table | Holds | Notes |
| --- | --- | --- |
| `library_items` | admin-curated images and 3D models | licence, source, author, credit, review mark, `model` bytes; draft until published |
| `jobs` | the Postgres queue | `SKIP LOCKED` claim, heartbeat, backoff, `run_after`, stale recovery |
| `settings` | runtime settings | edited in the admin console |
| `quota_requests` | a student asking for more space | admin decision recorded |
| `notifications`, `push_subs` | web-push subscriptions and sent notices | |

## Sizing, measured

`pg_dump --format=custom` of the empty schema: **123,157 bytes**. One lecture with a 40,000-character Arabic transcript
plus a 15 KB pack plus 61 KB of embeddings adds **106,382 bytes** to that dump (0.68 of the raw bytes). Use this when
sizing a backup bucket: see `docs/PRODUCTION_READINESS.md`.

## Relationships that matter

- `users 1..* subjects 1..* lectures 1..* uploads / chat_threads / notes`.
- `lectures 1..* agent_runs 1..* agent_steps`; steps cascade on run delete.
- `lectures 1..* quiz_items`, `lectures 1..* mastery`, `lectures 1..* ai_cache` — all deleted with the lecture.
- `medical_sources 1..* medical_chunks`; a chunk is only quotable while its source is published.
- `jobs` references its subject through `payload` (JSON), not a foreign key, so a job survives a lecture being deleted
  and fails cleanly instead.

## Migration list (head 0038)

`0001` initial schema · `0002` mastery · `0003` quiz items · `0004` notebook · `0005` exam refs · `0006` library ·
`0007` image labels · `0008` my subjects · `0009` quota requests · `0010` ai management · `0011` ai call log ·
`0012` ai limits · `0013` key set at · `0014` flashcards · `0015` study events · `0016` planner ·
`0017` note tags and video url · `0018` chat source · `0019` note scene · `0020` password reset · `0021` soft delete ·
`0022` phone verification · `0023` qa cache feedback · `0024` text-only ingest · `0025` chat threads ·
`0026` error log notifications · `0027` open usage caps · `0028` provider failover · `0029` push subs ·
`0030` web sources · `0031` cite refs · `0032` fsrs · `0033` seg vecs · `0034` ledger source ·
`0036` ai provider weight · `0037` medical knowledge · `0038` ai router.

**There is no `0035`.** Three revisions were merged from parallel branches (`0036`, `0037`, `0038`), so head order comes
from `down_revision` links, not filenames. It is consistent today (the Alembic test proves it), but the next parallel
merge can collide on a revision id. Recorded as D-13 in `docs/ENGINEERING_AUDIT.md`; not changed, because editing an
applied migration is exactly what rule 1 forbids.

## Index coverage and known gaps

61 index/unique/foreign-key declarations exist across the models. The hot paths that are indexed: session lookup by
token hash, lecture by `user_id`, upload by `(user_id, sha256)`, job claim by status and `run_after`, rate events by key
and time, `medical_chunks` for retrieval.

Not verified in this pass: no query plan was measured, so N+1 and missing-index questions are open (P-01 in the audit).
Before adding an index, measure with `EXPLAIN (ANALYZE, BUFFERS)` on a realistic row count.

## Working with the schema

```bash
cd backend
python -m alembic upgrade head                 # apply everything
python -m alembic revision --autogenerate -m "what changed"   # then READ the generated file
python -m pytest -q tests/test_zz_alembic.py   # upgrade from empty + drift check
```

Never run `drop`, `truncate` or a data-destructive statement against the live database. A schema change goes out as its
own deploy, separate from a feature change, because rolling back an image does not undo a migration.
