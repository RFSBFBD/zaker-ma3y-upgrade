# Architecture

## Services
web (nginx, Angular build, proxies /api) - api (FastAPI) - worker (Postgres-backed queue, SKIP LOCKED, idempotent keys, backoff, stale-job recovery) - db (Postgres 16). Migrations: Alembic, run by a one-shot `migrate` service.

## Bounded agent workflow
Typed goal plans (study_pack, answer) over a tool registry. Each step is checkpointed (agent_runs/agent_steps). Hard limits: model calls per run, steps per run, one retry for transient errors, one repair attempt for invalid output. Budget: every model call reserves cost under a Postgres advisory lock and is finalized or released, with idempotency keys. Runs above a cost threshold wait for admin approval. Untrusted model output is validated with pydantic, checked against the lecture text, and rendered as plain text only (never HTML/SVG from the model). The content map is drawn by our own code from validated labels. Answers cite lecture segments or abstain. Image generation is a disabled tool. Admin traces show tool, status, cost and timing, never lecture content.

## File lifecycle and storage
Upload -> content hash (dedupe per account) -> temp quota check -> Markdown conversion job -> verification -> original deleted. Derived artifacts (Markdown + study pack) count toward the account quota. PDFs with images or no text layer fail unless the student accepts loss; there is no OCR. Audio transcription needs the AI key and is not claimed lossless. Failed originals are kept at most failed_retention_hours (default 24), abandoned uploads at most 1 hour; the worker purges them. Deleting a lecture removes Markdown, pack, chat, cache rows and any remaining original.

## Weak grounding checks (read this)
The only automatic check on summaries, answers and quiz questions is lexical: the share of the claim's words that also appear in the cited lecture segments (answers: >= 5%, quiz: >= 40%). It catches content that shares nothing with its source. It does NOT prove medical correctness, does not catch a wrong claim that reuses source words, and is not adequate diagnostic evidence of a student's level. Self-marked progress is self-assessment. The UI says so.

## Security
argon2id passwords, hashed session tokens in httpOnly SameSite=Lax cookies, CSRF token on every unsafe method, same-origin check on login/signup, Postgres sliding-window rate limits (login, signup, upload, ask), tenant checks on every lecture route, admin-only routes, security headers and CSP in nginx.

## Known limits
- Gemini free tier: Google may use submitted content to improve products. Do not use real student data on it. The paid tier needs an explicit decision.
- Medical correctness of generated content cannot be guaranteed. Faculty style policies are marked unreviewed. No curriculum is assumed.
- Single worker process, single Postgres, local volume for temp files. Scaling means more worker replicas (the queue is safe for that) and a managed Postgres.
- Hosting is not decided.
