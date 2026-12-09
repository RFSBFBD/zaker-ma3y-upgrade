# Smallest end-to-end live test (approved by the user for max 6 total HTTP requests; see status at the bottom)
Scope: fictional lecture text only (no student, patient or real lecture content), provider Cloudflare Workers AI, model @cf/openai/gpt-oss-120b, the already-approved Free account. Nothing paid.

| Step | Real model calls (max) | What it proves |
|---|---|---|
| 1. One fictional lecture (~500 words, Egyptian Arabic with English terms) through the study_pack goal | 2 (generate + at most one repair) | JSON reliability and parse gates on a realistic input, citations against real segments, important-marker flags |
| 2. One same-language question | 1 | grounded answer or honest abstain |
| 3. One cross-language question (English question, Arabic lecture) | 3 (query rewrite, answer, judge) | the cross-language gate and rewrite on real output |
| Total | at most 6 | |

Free-allocation safeguard: the diagnostic call used about 16.4 Neurons for 315 tokens (~0.05 per token). Six calls of up to ~4,000 tokens each is under ~1,300 Neurons, about 13 percent of the 10,000 daily allocation (an estimate from one sample, not a guarantee).
Hard stops, all already in code: per-run model-call limit and the shared budget gate (the rewrite, answer and judge calls share it and fail closed), max_tokens per call, provider errors map to honest failure, a 429 is retried once at most in normal operation. For the live test the HTTP client is wrapped in `RequestCeiling` (provider.py): it counts EVERY outgoing request, retries and failed attempts included, and refuses to send the request past the cap (6), so the cap is on total requests, not logical calls. Added for the test only: run from a throwaway local database with the test account, set the app's daily cap low, no other users, and delete the run data afterwards. Stop at the first provider error other than one retry. The token is read from the vault into the process environment, never printed or logged.
Not covered by this test (stays open): speech-to-text (Cloudflare adapter has none), real lecture quality, load, hosting, phone verification, container smoke.

## Log in once per live run

`POST /api/auth/login` allows 8 attempts per phone per 10 minutes (`login:{phone}` in `app/api/auth.py`, plus `loginip` at 600 per 10 minutes). That is the right protection for students, not a bug, and live tests have to live with it: a script that logs in before every case spends the whole allowance and then gets `429 rate_limited` halfway through. It happened on 2026-12-09 while testing the auto cards: the Arabic case passed, and the English case could not start until the window cleared.

Rules for any live test script:
- Log in once, keep the session cookie, and send the `csrf` value from the login response as `x-csrf-token` on every write (`app/api/deps.py` checks it).
- Reuse that session across cases and across reruns; log in again only after a 401.
- Do the slow steps over the API (upload, conversion polling) and use the browser only for the step under test, so one login covers the whole run.
