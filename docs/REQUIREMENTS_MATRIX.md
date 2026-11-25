# Requirements and test matrix

Status words are strict. **Verified** = exercised by an automated test or a real-browser journey in this repo's build environment. **Implemented, AI-untested** = code exists and is tested only against a scripted test provider or a mocked HTTP transport; nothing here has been run against a real model. **Partial** = a smaller version exists. **Not built** = does not exist. Local green tests do not mean launch-ready.

Last updated at the commit that adds this file. Counts: see the commit message / CI output of your own run.

| # | Requirement | Status | Evidence / gap |
| --- | --- | --- | --- |
| 1 | Open signup with full academic profile (faculty incl. "other", level, stage) | Verified | backend identity tests, browser signup journey |
| 2 | Whole medical cohort, no curriculum assumed | Verified (profile only) | Faculty registry + free-text "other". No syllabus content is shipped. |
| 3 | 3-day trial, one subject, usage caps, lock, unlock button | Verified, one gap | State machine tests; locked screen in real Chrome. The unlock WhatsApp number is deliberately empty until the owner decides it (no link is shown meanwhile). Unlock itself is a manual admin action. |
| 4 | Upload text / PDF-with-text / audio | Verified for text and PDF; audio upload verified, transcription AI-untested | convert tests; mixed PDF accept-loss journey |
| 5 | In-browser recording, summary after recording ends | Partial | Recorder verified in desktop Chrome with a FAKE microphone only. Real mic and Safari/iOS (MP4) untested. Summary generation is AI-untested. |
| 6 | Summary, explanation, content map, brainstorming questions | Implemented, AI-untested | Study-pack agent goal with citation check and one repair call; scripted-provider tests only. Quality for real lectures unknown. |
| 7 | Educational illustrations | Partial | Only the SVG content map drawn by our own code from validated labels. No anatomy/process illustrations, no image generation. No medical-image accuracy is claimed or checked. |
| 8 | Ask questions about the lecture, grounded and cited | Implemented, AI-untested | Answer goal, citation validation, abstain path. Grounding check is a weak lexical check (about 40% match), never medical correctness. |
| 9 | Understand the student's intent | Partial | Prompt policy adapts to the profile; three fixed goals (study pack, answer, quiz). There is no intent classifier or router. |
| 10 | Thorough teaching + continuous evaluation | Partial | Quiz with deterministic grading, Leitner mastery from the student's own marking (self-assessment). No adaptive difficulty, no spaced-review scheduling UI beyond "due" flags. |
| 11 | No lag, honest pending states | Verified in the UI | Async jobs, polling, status labels. No promise of zero wait; real model latency unmeasured. |
| 12 | Free-first admin AI orchestration, hard caps | Verified with scripted provider | Daily/user budget gate, per-run call and step caps, approval gate, kill switch. Real prices and free-tier limits must be re-verified before use. |
| 13 | Transparent AI identity | Verified | Footer disclaimer on every page; no doctor impersonation. |
| 14 | Bounded agent system (tool registry, state, checkpoints, idempotent jobs, observability, approval) | Verified, state not formally typed | Registry, persisted per-step outputs, resume without redoing steps, idempotency keys, step trace in admin, approval gate with worker completion test. State is a JSON dict, not typed schema classes. No metrics/alerting stack. |
| 15 | File management UI, quotas, delete, retention | Verified | Quota, dedupe, delete propagation, bounded failure retention, abandoned/orphan purge, original deleted only after verified conversion. Derived artifacts count toward quota. |
| 16 | Admin console | Verified | Users, quotas, lock/unlock/activate, runs, trace, approvals, settings, kill switch. Journeys at 320/390. |
| 17 | Angular + FastAPI + Postgres + separate worker | Verified | Real Postgres in tests. |
| 18 | Docker/Compose dev/prod, non-root, no secrets in images | Config reviewed, smoke stale | No Docker engine in the build sandbox. The only passing container smoke ran at schema 0001 (CI run 45658828596, commit dfbe826). Migrations 0002 and 0003 were never smoke-run in containers. |
| 19 | Real provider integration (Gemini) | Adapter built, never called for real | Request shape and error mapping tested against a mocked transport. No key, no privacy-terms review, no real call. Free tier may use data to improve Google products (see `ai_tier`). |
| 20 | Account safety | Partial | CSRF, rate limits, tenant isolation tested. Not built: password reset/change, profile edit, account self-deletion, phone verification. |
| 21 | Hosting, HTTPS, backups | Not decided / not built | No verified free no-card production route. No backup job. |
| 22 | Accessibility, load testing, security review | Not done | No audit, no load test, no external review. |

## Remaining before any launch claim
Real-provider test (key via vault after terms review), container smoke on the latest schema, real-mic and Safari recorder test, WhatsApp contact decision, hosting + HTTPS + backups, password reset and account deletion, illustrations beyond the content map, intent routing.
