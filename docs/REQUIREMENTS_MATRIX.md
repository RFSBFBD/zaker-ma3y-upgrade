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
| 7 | Generated educational illustrations | Not built (contract + honest unavailable state only) | `ImageProvider` contract, `capabilities.illustrations=false`, endpoint returns 503, UI says unavailable. Gemini image generation is paid-tier only ($0.039/image per Google's page), so it is blocked on an owner decision. The code-drawn SVG content map supplements but does not satisfy this row. A Cloudflare Workers AI adapter (FLUX schnell, inside the free daily allowance) is written in `app/core/aiimage.py` but is deliberately **not wired** to the endpoint: `POST /lectures/{id}/illustration` answers 503 when no image provider is configured and 501 otherwise, until an approved adapter and cost gate exist. So "the adapter exists" and "the feature is not built" are both true — the missing piece is the wiring plus the owner's cost decision, not the drawing code. See docs/ILLUSTRATIONS.md. |
| 8 | Ask questions about the lecture, grounded and cited | Implemented, AI-untested | Answer goal, citation validation, abstain path. Grounding check is a weak lexical check (about 40% match), never medical correctness. |
| 9 | Understand the student's intent | Partial, rule-based | Deterministic Arabic/English keyword router (explain, simplify, compare, example, define, memorize, summarize, clinical, quiz_me) changes the answer style; quiz_me skips the model and routes to the weakest concept. Not a learned classifier; unmatched phrasing falls back to plain grounded answers. Tested without a model; real-model behavior untested. |
| 10 | Thorough teaching + continuous evaluation | Partial | Quiz with deterministic grading; Leitner mastery; adaptive difficulty (foundation / application / challenge) from the mastery box and recent misses, shown with a reason for the next concept. Difficulty is a prompt instruction: whether a real model honors it is untested. Self-marking is self-assessment, not measured ability. |
| 11 | No lag, honest pending states | Verified in the UI | Async jobs, polling, status labels. No promise of zero wait; real model latency unmeasured. |
| 12 | Free-first admin AI orchestration, hard caps | Verified with scripted provider | Daily/user budget gate, per-run call and step caps, approval gate, kill switch. Real prices and free-tier limits must be re-verified before use. |
| 13 | Transparent AI identity | Verified | Footer disclaimer on every page; no doctor impersonation. |
| 14 | Bounded agent system (tool registry, state, checkpoints, idempotent jobs, observability, approval) | Verified; step outputs typed (state_schema.py) | Registry, persisted per-step outputs, resume without redoing steps, idempotency keys, step trace in admin, approval gate with worker completion test. Each tool declares the exact keys and types it may add to the run state (strict pydantic, extra keys forbidden, skip must be only the marker); an undeclared or mistyped output fails the step as bad_step_output. This checks shape, not correctness. The stored run state is still a JSON column. No metrics/alerting stack. |
| 15 | File management UI, quotas, delete, retention | Verified | Quota, dedupe, delete propagation, bounded failure retention, abandoned/orphan purge, original deleted only after verified conversion. Derived artifacts count toward quota. |
| 16 | Admin console | Verified | Users, quotas, lock/unlock/activate, runs, trace, approvals, settings, kill switch. Journeys at 320/390. |
| 17 | Angular + FastAPI + Postgres + separate worker | Verified | Real Postgres in tests. |
| 18 | Docker/Compose dev/prod, non-root, no secrets in images | Partly verified without Docker | No Docker engine in the build sandbox, so no container has been built or run since schema 0001 (CI run 45658828596). Checked instead on 2026-11-26: `alembic upgrade head` on a real PostgreSQL through 0008, downgrade to 0006 and re-upgrade, and the pack loader run twice (idempotent); a built wheel installed in a clean venv now contains the library pack (before the fix it contained none, so the compose `migrate` step would have failed); the nginx CSP the web image sends was replayed in Chrome (it blocked the inline stylesheet loader and WebAssembly; both fixed). Still unverified: image builds, nginx itself, read-only filesystems, the compose healthchecks, `scripts/smoke.sh`. |
| 19 | Real provider integration (Gemini) | Adapter built, never called for real | Request shape and error mapping tested against a mocked transport. No key, no privacy-terms review, no real call. Free tier may use data to improve Google products (see `ai_tier`). |
| 20 | Account safety | Partial | Built and tested: profile edit, password change with current-password proof (rate limited, ends other sessions), self-deletion (password + typed phrase, erases content and files, tombstone keeps only a phone hash and trial dates). NOT built: password reset (needs a verified channel), phone verification. Repeat-trial prevention is NOT complete: unverified numbers can be changed freely. See docs/IDENTITY_AND_RESET.md. |
| 21 | Hosting, HTTPS, backups | Not decided / not built | No verified free no-card production route. No backup job. |
| 22 | Accessibility, load testing, security review | Not done | No audit, no load test, no external review. |

## Remaining before any launch claim
Real-provider test (key via vault after terms review), container smoke on the latest schema, real-mic and Safari recorder test, WhatsApp contact decision, hosting + HTTPS + backups, phone verification and password reset (channel + cost decision), generated illustrations (paid-tier decision), security/accessibility/load checks (see next section when run).

## Scoped local checks (single machine, no real AI, not an audit)
- Route authz sweep (tests/test_security_sweep.py): every API route refuses anonymous callers; admin routes refuse students; writes need CSRF; cookie HttpOnly + SameSite=Lax; identical login errors. API docs are off unless MSP_ENABLE_DOCS=1.
- Accessibility: axe-core (WCAG2 A/AA, 390px) on login, signup, home, account, lecture (summary/map/ask/progress) and admin: 0 automated violations after contrast and progressbar-label fixes. NOT done: manual screen-reader testing, keyboard-only audit, other viewports.
- Load: 1 CPU sandbox, local, threaded client, local demo server. 50 concurrent: /api/health ~2500 req/s; /api/me ~390 req/s p95 187ms; /api/lectures ~540 req/s p95 143ms; 0 errors. NOT done: real network, Postgres, worker under load, real AI latency, upload load.
- NOT done: penetration test, dependency audit, TLS/headers at the API layer (nginx only).

## Handwritten note reconciliation (user photos 7:xx and 8:00 PM; only legible text, nothing invented)
| Note line (as read) | Status in code today |
|---|---|
| Analyze thinking about Drs (circled 1) | Not built. Meaning unclear: analysis of how doctors/lecturers think? Needs the user. |
| Add Dashboard => to write | Notebook page (/النوتبوك) built: write, draw, paste/upload images, popup viewer, save, print. Reading of the note line is partly uncertain. Browser journey and tests done. |
| Add Art and "src board" | Drawing canvas (pen, color, size, clear) saved into the note as a PNG: built. "src board" unreadable, not assumed. |
| App English and translate to Arabic | PARTIAL, mostly done: EN/AR switch (browser-only, flips dir) covers shell, login, signup, home, lecture, account, notebook, faculty/stage names, size units. Admin console now translated too (labels, buttons, statuses; EN screenshot checked, axe 0 in EN and AR; API error messages inside it stay Arabic). NOT translated: server error messages (Arabic from the API), AI-generated content (language of the lecture), the delete-confirmation phrase (must be typed in Arabic as the server expects). axe 0 violations in EN on login, signup, home, account, lecture. Stored notes use dir=auto so Arabic notes are not forced LTR. |
| Logo => thinking about it | web/src/app/logo.ts exists (working logo, name is a working name). Final logo not decided. |
| Colour: girl => pink + vanilla latte; boy => blue + black | Built as two manual, reversible themes (pink and latte, blue and black) plus the classic one. Not tied to gender or any profile field. Contrast checked with axe in all three. |
| Knowledge base / Local knowledge (API trains from it?) | Not built. Wording ambiguous. Training a model on user data is a privacy question: not assumed. |
| Notebook [Dashboard] User, save + print | Built (see above). Images are checked by file signature (PNG/JPEG/WebP only), max 1.5 MB, 10 per note, counted in the quota, deleted with the note or the account. Note text is capped at 20k characters. Private per user. "هنصنف كل..." is unread, no classification built. |
| Buttons: print, translate/language Arabic<->English | Print button and language switch built. Item wording uncertain, not settled requirements. |
| Logo + all details | Unclear. |

## Added after the handwritten note (8:00 PM clarifications)
| Item | Status |
|---|---|
| "This part is unclear" loop (explanation section -> concept marked not-understood -> simpler grounded re-explanation -> check question) | Built end to end. Section text comes from the stored pack, not the client. Re-explanation goes through the normal answer path (cited, abstains if unsupported or no key). Tested with scripted provider only; real-model quality unknown. The concept is picked by word overlap, so it can be missing or wrong. |
| Lecturer emphasis from past exams (user: "based on the exams the lecturer wrote, what he may focus on") | Built as a deterministic count, NOT a prediction and NOT AI: the student pastes past-exam questions for a subject; each lecture concept shows how many of those questions contain its words, with up to two quoted examples and a small-sample warning (<30 questions). Private to the student and same subject only, never pooled. Counts toward quota, erased with the account. Limits: text paste only (no PDF/photo of exams yet), word matching misses synonyms, and a small sample says little. No claim about future exams. |
| Cross-user "Local knowledge / API trains from it" | NOT built, meaning unresolved. Nothing pools or trains on student content. |
| Notebook printing | Long multi-page note (60 paragraphs + 3 images + a drawing) printed to A4 PDF: 4 pages, all 60 paragraphs present in the PDF text, images and drawing whole and unclipped. Print uses a plain-text mirror, not the textarea. Tested in headless Chrome only, not a physical printer or Safari. |

Clarification on past-exam emphasis: what exists is a word-count baseline only. It is NOT question-style analysis (question types, depth, wording patterns of a lecturer), which is not built. The 30-question flag is an arbitrary display threshold, not a validated confidence level; at any size the counts are lexical and the sample count is shown with them.

## Explanation language, markers, lecture notes popup (8:43 PM request)
| Item | Status |
|---|---|
| Explanation language chosen separately (same as lecture / English / formal Arabic / Egyptian colloquial) | Selector on the lecture page, stored in this browser only. Sent with ask, "unclear" and a new "explain this part in the chosen language" action. Backend whitelists the value (junk is ignored) and adds an instruction to the answer call. Does not rewrite the stored summary or explanation; those stay in the lecture's own language. Tested: prompt contains the right instruction, idempotent, no key gives an honest error, other users get 404. NOT verified with a real model: whether terms/names/phrases are actually kept untranslated is only an instruction (and not checked after the fact). Interpretation of the three choices is mine; user can correct. |
| Important points marked in summaries | Model flags 2 to 5 summary points (strict boolean in the typed output); shown with a highlight AND a "★ Important" text label (not color only). Only for lectures processed after this change; older packs have no flags. Flag quality depends on the real model, untested. Student-made marks are not built. |
| Side-icon notes popup in the lecture | Floating icon opens a panel on the lecture page (no navigation): create and edit notes linked to this lecture, text, pasted or picked images; same private notes as the Notebook page. Drawing on the Notebook page only. Commenting by drawing over an image is NOT built. Tested in Chrome at 390px (create, upload, save, reload, persisted), axe 0 violations. Interpretation of "prints" as notes is the user's wording to confirm. |

### Update (8:50 PM): selected-language explanations as the primary experience, image annotation
| Item | Status |
|---|---|
| Explanation tab in the chosen language | With a language chosen, each section can be generated in it (per section, or "explain all"). The generated text is shown first in a labeled green box ("AI-generated, <language>"), the stored source-language text stays under "Original text from the lecture". Generated on demand only (no automatic calls), stored in the lecture pack, so a second view costs no model call; counts toward the quota and is deleted with the lecture or account. Not stored if the answer path abstains. The stored pack itself is not rewritten. Real-model quality untested (term preservation is an instruction only). KNOWN WEAKNESS: the grounding check is lexical, so an English lecture explained in Arabic may be refused as "not supported" even when fine, since few words overlap; this is not tuned or verified with a real model. |
| Notes popup placement | The floating icon is bottom-start, hidden while the panel is open, with bottom padding so the footer and the Ask submit button stay clear (checked by hit-test at 390px). |
| Image annotation in the popup | "Annotate" on any image opens a drawing canvas over it (color, size, start over); saving creates a NEW image, the original is untouched. Mouse-driven in headless Chrome only; real touch and stylus, Safari and large photos are untested. Text labels on images are not built (freehand only). |

### Update (8:56 PM): cross-language grounding (functional blocker, design + tests, NOT real-model verified)
The lexical support check cannot compare an Arabic answer with English text. It is NOT weakened. An answer whose prose language differs from the cited source now needs two gates (learning/xcheck.py, new plan step verify_cross_language):
1. Deterministic anchors: every number in the answer, and every Latin term when the source is Latin script, must appear in the cited segments. An invented figure or term abstains BEFORE any judge call.
2. A separate judge call (answer + cited segments as data), strict JSON: supported must be boolean true AND contradicted boolean false. Malformed, missing, string "true", or any model failure abstains (fail closed). Same-language answers keep the old lexical gate and make no extra call.
Also: an Arabic question on an English lecture used to retrieve nothing (lexical retrieval). Now exactly one cheap rewrite call turns the question into search terms in the lecture's language; terms are used only for retrieval, bad output retrieves nothing and abstains, and the answer still passes all gates. Source-span citations are unchanged (the answer must cite real retrieved segments).
Tests (scripted provider): faithful paraphrase passes with a judge call and the judge sees the cited source; fabricated number and fabricated term abstain with 1 call; judge-reported contradiction abstains; malformed or truthy-string judge output abstains; judge cannot rescue supported=false or uncited answers; same-language path unchanged. LIMITS: the judge is a model opinion; the anchors only catch numbers and Latin terms, not a negation flipped in Arabic prose without a number or term (only the judge sees that). Extra cost: 1 judge call per cross-language answer (+1 rewrite when retrieval fails), through the same budget caps. All of it needs a real-model test before any readiness claim.
Notes popup is now a narrow side rail (content gets reserved space, no content under the icon), the annotation controls are sticky and reachable on a 520px-high viewport with a tall image (tall images scale small; no real software keyboard test).

| Long lectures (more than 24 segments, about 8,000 characters) | Built, fake-provider tested only for the splitting logic | study_pack runs one call per 24-segment window with local numbering, cites mapped back to the lecture's own segment numbers, parts merged in order (exact duplicates dropped with their cites merged, map ids prefixed per part). Fails closed: one bad or truncated part fails the whole run and nothing partial is saved; needs more calls than the per-run cap (default 3) fails before any model call (admin must raise the cap, it is never raised silently); max 12 windows; no repair call for multi-part packs (weak items stay flagged). Real-model behavior of multi-part packs NOT live-tested. |

## Library, 3D and faculties (Nov 26 request)
| Item | Status |
|---|---|
| Faculties: human-medicine, dentistry, physical-therapy, pharmacy, nursing, veterinary, agriculture, education-biology, other (free text) | Verified (registry test, signup/profile read the list from the server). Style lines unreviewed by a specialist. |
| Library items shared across faculties and subject tags (many-to-many, one source and credit per item) | Backend verified (tests/test_library.py, real Postgres). A student sees only their faculty plus all-faculty items; other faculties' items are not found. |
| Admin create / publish / retire / delete library items, open-licence whitelist, credit required, GLB header and preview checks | Verified: backend tests plus admin web UI (web test; real Chrome journey at 390px, axe 0). |
| Add a library item to a note as a sticker (quota and 10-image limit apply) | Verified (backend tests; real Chrome journey: tap and a synthetic drop event). Real mouse drag-and-drop from the bar is not tested. |
| 3D model pipeline (STL to small GLB, atlas colours) | Verified on 7 real BodyParts3D parts (17 to 479 KB). Colours are atlas convention, not source data. |

| In-note 3D viewer (three.js, lazy chunks, one live viewer, snapshot to credited sticker) | Real headless Chrome journey with SwiftShader software GL: model renders, drags rotate, snapshot lands in the note as a credited sticker; no-WebGL path falls back to the preview image. Phone GPU performance NOT measured. Heart GLB colour fixed to match its preview. |
| Pencil photo notes with named regions | Built: open any note photo or drawing, drag a box on it, name it, save (max 20 boxes, 40 chars, clamped, private; migration 0007). Real Chrome journey with mouse: two boxes drawn, saved, survived a reload. Labels are typed by the student; NO handwriting or OCR reading (needs a separate approved live AI test). Untested: real touch/stylus, Safari, very large photos, printing the labels. |
| Subject chosen in the student dashboard ("my subjects") | Built: dashboard card lists the library subject tags that exist for the student's faculty (published items only), pick up to 8, save (migration 0008, users.my_subjects). GET/PUT /api/my-subjects, CSRF, unknown or other-faculty tags refused, changing faculty clears the choice. The library bar opens on "my subjects" with an "All" chip; nothing chosen = unchanged behaviour. Not chosen at signup. Real Chrome journey at 390px (choose, save, reload, bar filtered). Subject tags are admin-entered English slugs, so only one tag (anatomy) exists in the built-in pack; names are not translated. Migration 0008 tested on the test DB only. |
| Library content (actual models/images per faculty) | 7 BodyParts3D 3D parts (medical faculties) and 1 public-domain agriculture photo (USDA NRCS soil profile), all DRAFT until published. Nothing else loaded. Per-faculty free-source research and exclusions: docs/FREE_SOURCES.md. Medical accuracy of Arabic labels not reviewed by anyone. |
| Built-in content pack (7 BodyParts3D items, 452 KB, loaded at deploy, items start as DRAFT until a human publishes) | Verified by tests (load, idempotent, draft, bad licence refused). The compose step that runs it is NOT run (no Docker). |
| Student library bar in the lecture notes popup, sticker board (move, pinch resize and rotate with touch, buttons, credit line) | Verified in real Chrome with CDP touch events at 390px (drag, two-finger pinch), 3 web tests, backend layout tests (clamped, private, sticker-only). Not tested on a real phone. Bar is also in the Notebook page (P5, real Chrome 390px; stickers are not in the notebook print view). |
| Student deletes own lectures, notes, note images; storage meter with remaining; admin per-student quota | Verified in real Chrome (usage returns after delete; over-quota upload refused; admin quota change shown to student). Delete confirmation is the native browser confirm. |

## Added in B1 to B9 (study features, Nov 26)
Status words as above. "Fake provider" = scripted test provider only; nothing in this table has run against a real AI model except two fictional Free-tier runs earlier.

| Feature | Status | Evidence / gap |
|---|---|---|
| Flashcards, spaced review (B3a) | Verified | API tests; real Chrome journey (add, reveal, grade, schedule, delete) |
| AI flashcards from a lecture (B3b) | Fake provider only | Unit/API tests with citation + support gate; button never clicked in real Chrome with an AI-built pack |
| Summary modes, depths, quiz types (B4) | Fake provider only | API tests; quiz count selector (1/3/5) is in the lecture UI; request count verified in Chrome, the queue/next-question flow in unit tests only |
| Progress, streak, readiness (B5) | Verified for streak/history in Chrome; readiness with real data not run in Chrome | tests + pr.js journey |
| Study planner (B6) | Verified | tests + Chrome journey (exam date, plan, overdue, regenerate keeps manual tasks). No reminders or notifications. |
| Note tags, search, review file (B7) | Verified | tests + Chrome. Review file has no images. |
| YouTube link plus pasted transcript (B7) | REMOVED by the user's decision (Phase 8) | Recordings are uploaded instead |
| External-knowledge answers, labelled (B8) | Fake provider only | Opt-in, always labelled. No web search, no page citations. |
| Video links on citations (B8) | REMOVED with YouTube (Phase 8) | n/a |
| Note canvas: pen, arrow, rectangle, ellipse, text, frame, comment, move, resize, undo (B9) | Verified | 14 backend + 11 web tests; Chrome journey at 390px with mouse events. Not tried on a real touch phone. Frames do not group; comments are sticky labels. |
| Inline 3D models on the note, several, draggable, resizable, orbit, above/below drawing button (B9) | Verified in headless Chrome | Max 6 per note, max 3 live WebGL views (others show the preview image). Pinch-resize not built. |
| Dock of 3D models and stickers beside the canvas (B9) | Verified in headless Chrome (3D and a 2D demo item) | The old duplicate dock is removed; 3D popup viewer with snapshot is a button in the canvas dock. |
| AI management at 390px | Verified (no sideways scroll, 0 overflowing elements) | Real Chrome |
| Not built / excluded | | Voice Tutor and Shared Study Rooms (excluded by the user), cross-user learning, per-student AI limit override screen, real provider live test |

## Phase 5 (free-tier items)
- Per-student AI limits screen: done, tested (backend + Chrome 390px).
- Plan reminders: in-app card only (no push); backend test + Chrome journey.
- Password recovery: admin-assisted one-time code (8 digits, 30 min, single use, no new code while one is still valid (used or expired frees it), shown once on the admin page and handed over manually by the admin, rate-limited, sessions revoked). Automatic delivery is intentionally not built (user decision: manual).
- Repeat-trial prevention: PARTIAL. Existing unique phone + tombstone + signup IP rate limit; new admin-only same-network signal (no blocking). Real prevention needs phone verification, NOT built.

## Phase 6 (owner decisions 16:13-16:17)
- Deleted accounts: kept 15 days, restorable by an admin (admin page button), then erased by the worker (and when the admin list loads). Login for a deleted account with the right password says it is restorable. Tested (backend, Chrome).
- WhatsApp unlock number: already a DB setting entered on the admin page (validated digits only, no default). Chrome-checked end to end: admin saves it, locked student sees the wa.me link.
- Manual phone verification (no paid service, nothing sent automatically): setting `require_phone_verification` (default ON, admin can switch it off). A new signup is pending and locked (trial starts only when confirmed). The admin presses Allow, or generates an 8-digit code (hashed, 30 min, single use, one active at a time, shown once) and sends it himself by WhatsApp to that number; the student types it. Attempts are rate limited (5 per 10 min). It proves control of the number only as far as the admin's own WhatsApp exchange does. Existing accounts are unaffected.
- Repeat-trial prevention: still partial. Manual verification, unique phone, tombstone and the same-network signal help, but a person with several phone numbers can still get several trials.

## Phase 7: answer cache + feedback + admin review (design proposal, phase 1)
- Cache: an identical normalised question on the same lecture is served from the stored answer (no model call, no charge, labelled). Thumbs-down stops a stored answer being served.
- Feedback: per-student thumbs on answers (own data only).
- Admin review: only for lectures the admin owns. Student lectures and questions are never listed (404). Review, edit, reject, promote to a DRAFT shared answer (open licence, credit, https source), publish/retire. Students browse published ones at /أجوبة-مراجعة (read-only library; not auto-served in Q&A).
- Not built: tool registry, small self-hosted models (postponed).

## Phase 8: text-only study material (YouTube removed)
- YouTube link/transcript route, UI, API field and tests are removed (migration 0024 drops lectures.source_url).
- Recordings and PDFs: converted to text by the worker (recording: real AI transcription in 10-minute chunks; PDF: text layer). The original is deleted as soon as the text is verified; only the text (and study pack) counts toward the quota. Waiting originals are temp space (separate cap), 0600 files in a 0700 folder, never named after the student's file.
- Exact duplicate: same SHA-256 from the same student is stopped before any AI work and not charged.
- Near-duplicate: after extraction, word-3-gram Jaccard against the same student's other lectures (setting `dup_similarity`, default 0.6). The text is not stored, the original is deleted, no study-pack call. Other students are never compared. Limit: two different recordings of the same lecture (different speakers or wording) are not caught.
- Failure: a failed recording keeps its original for `failed_retention_hours` (24) so Retry works; finished chunk transcripts are saved (`uploads.partial`) so a retry never pays twice; the student sees the reason. Nothing half-stored: a failed conversion stores no text.
- Limits: `max_upload_mb` 200, `max_recording_min` 240, trial per-recording cap unchanged. Gemini free tier is rate limited per day (about 1 request per 10 minutes of audio here); see the report.

## Phase 9 (canvas + provider)
| Item | Status | Evidence |
|---|---|---|
| Pinch to resize on the note canvas | Built, tested with synthetic CDP touch in headless Chrome only, no real phone | commit b87817d, web specs, Chrome journey at 390px |
| Frame that groups its elements | Built and tested | commit 1f4a818, web specs, Chrome journey |
| Threaded comments | Built and tested (server validation + Chrome) | commit 2288452, test_scene.py, Chrome journey |
| openai_compat adapter | Built, tested against a MOCKED transport only. No real vendor was called. Cost accounting uses a conservative ceiling, not a vendor price. | tests/test_openai_compat_adapter.py (19 tests) |

## Phase 10 (chats, usage, retrieval, permissions, photos)
| Item | Status | Evidence |
|---|---|---|
| Named chats per lecture, export | Built and tested | commit 6c1b975, migration 0025, Chrome journey chat.js |
| Visible usage (student Account page) + global daily cap (`ai_daily_requests_global`, 0 = off) | Built and tested. Admin Usage page also lists requests refused/failed AFTER a model call (they use free-tier quota and are not in the totals) | commits 25aa567, b61e8ea |
| Truncated stored answer | Mitigated, root cause NOT proven (could not reproduce): Gemini finishReason other than STOP is rejected, incomplete-looking answers are never shown or cached | commit bb9650e |
| Retrieval quality | Paragraph-aware segments + IDF scoring. On a fixed fictional set: answerable correct 5/8 to 8/8. Top-k stays 5 (top-3 refused broad questions). Broad "list everything" questions over a long lecture stay weak at any k (not fixed: costs more tokens). No token saving shipped. | commits 173fe1a, b61e8ea, tests/test_retrieval_quality.py |
| Mic permission with clear denied message | Built and tested. Real browser permission dialog not capturable in headless Chrome; real phones not tried | commit 56cd84e |
| Several photos in one upload, camera capture | Built and tested with real Gemini on clean printed text, Chrome fake camera. Text only, originals deleted, duplicates blocked. Only the Gemini adapter reads images. Real phone camera not tried | commit ba0aead, tests/test_image_ingest.py |
| Handwriting OCR | Same pipeline. Measured on 10 SYNTHETIC handwriting-style images (not real hands): English CER 0.0 on 5/5, Arabic CER 0.0 on 3/5 and 2.5-3.3% on the 2 calligraphic ones, with meaning-changing errors. See docs/eval/handwriting | this commit |

## Phase 11: reliability and friendly errors

| Requirement | Status | Evidence |
|---|---|---|
| Upload shows a progress bar | Built (XHR upload progress), tested with fake XHR in unit tests and in headless Chrome at 390px. Real phones/slow networks not tried | web/src/app/api.spec.ts, screenshots p1-retrying-390 |
| Auto-retry on network/server errors | Server retries provider errors up to 3 times (20/60/180 s) while the student sees "processing"; client retries uploads 3 times with growing pauses. Clear refusals (bad file, quota) are not retried | tests/test_problems.py, api.spec.ts |
| After the last retry: calm message, problem sent to the admin | Built. Student sees "try again shortly"; the real reason (code + technical detail, no lecture/chat content) goes to the admin log with the account name | tests/test_problems.py, p1 Chrome journey |
| Admin problem log with "تم الحل" and student notification | Built (/الإدارة/سجل-المشاكل). Resolving notifies the account owner; shown as a banner on Home | tests/test_problems.py, p1 Chrome journey |
| Crashes (500) never show technical text | Global handler returns a friendly message and logs the real error | tests/test_problems.py |
| AI usage caps open for all students | Default daily spend caps and trial question cap are 0 = no cap; ledger, admin limit controls and usage page stay. Provider-side rate limits still give the friendly message. Free-tier risk: many students can exhaust the provider's free quota | tests/test_problems.py, migration 0027 |

## Phase 12: broad "list everything" questions

| Requirement | Status | Evidence |
|---|---|---|
| Broad/list questions on long lectures | Built: list intent (اذكر/عدد/اسرد/كل ال.../list/name all...) retrieves 16 segments instead of 5; normal questions keep k=5. Measured with real Gemini on the fictional long set: 8 answerable + 2 broad, before 6/8 correct + 2 broad abstained (8898 tokens); after 10/10 correct (17873 tokens). Unanswerable set unchanged (1 of 6 answered, 0 unsupported). Cost: a broad question is about 4.4k tokens vs about 1.2k for a normal one | tests/test_problems.py (detector + retrieval), /tmp eval run p2k16 |

## Phase 13: several AI providers with automatic failover (P2b)

| Requirement | Status | Evidence |
|---|---|---|
| Automatic failover across any number of providers | Built: chain = task route, then primary, then fallbacks by priority. A provider error moves the SAME prompt to the next one; all answers pass the same format and grounding checks. Tested with fake HTTP providers only; no real second vendor key tried | tests/test_failover.py |
| Quota/limit hit skips the provider for a while | 429 puts it on a 15 min cooldown (401/403: 30 min), a new key clears it; a provider over the daily limit the admin entered is skipped before it fails | tests/test_failover.py |
| Admin early warning | Per-provider usage today (requests, tokens, % of the admin-entered daily limit, cooling down/out), warnings at 80%, "all exhausted", "no backup provider", also written to the problem log. Remaining quota is NOT read from the vendor (free tiers do not expose it): it is calculated from our own call log against the limit the admin types | tests/test_failover.py, ai-admin.spec.ts, screenshot p2b-admin-providers-390 |

## Phase 14: push notifications (free Web Push)

| Requirement | Status | Evidence |
|---|---|---|
| Push when a lecture is ready or a problem is solved | Server side built and unit-tested: VAPID key pair (private half encrypted at rest), subscribe/unsubscribe, only real push-service hosts accepted as endpoints (no SSRF), 410/404 devices forgotten, generic text only (no lecture/chat content). The real pywebpush encryption/VAPID path was run up to the HTTP post. Service worker (sw.js) is served and registers in Chrome | tests/test_problems.py, account.spec.ts |
| Student opt-in on the account page | Built (button, states: unsupported / blocked / on) | screenshot p3-push-card-390 |
| Delivery to a real phone | NOT TESTED: needs HTTPS and a real device. In headless Chrome subscribing fails (no push service reachable) and the student sees a calm retry message. iPhone needs the site added to the Home Screen first | limit |

## Phase 15: learning option A (deep search) and B (admin suggestions)

| Requirement | Status | Evidence |
|---|---|---|
| Deep search before any AI call | Built: exact cache, then a reworded question already answered for the SAME lecture (word-overlap >= 0.8, same intent, same numbers, never a bad-rated answer), then the published reviewed open-licence library answers for the student's faculty (>= 0.85, shown with licence and credit, never drafts). No model call for a hit. Lexical only, no embeddings yet. Measured on 34 fictional eval questions (561 pairs): 0 false matches, highest wrong pair 0.67; real rewordings 0.83 to 1.0, one reworded form (0.6) is not matched, which is safe (it just calls the model) | tests/test_deep_search.py |
| No cross-user learning | Only the student's own lecture cache and the admin-published library are searched | test_deep_search.py, test_qa_cache_review.py |
| Admin suggestions (system watches itself) | Built: failing provider (>=30% of >=5 calls), many abstains, bad-rated answers (counts only), recurring problems, cache savings. The only action is "demote provider", behind a button; everything else is informational. No student text used | tests/test_deep_search.py, suggestions.spec.ts |

## Phase 16: chat source mode, free web lookup, per-student saved answers

| Requirement | Status | Evidence |
|---|---|---|
| Chat toggle: my sources only / from the web (deep search); choice sticks per chat | Built (UI + localStorage per lecture and chat). Default is sources only | lecture.spec.ts, screenshot w3-chat-390.png |
| Not found in the lecture: offer a button, never go outside silently | Built: abstained answers get "allow deep search for this question only" | lecture.spec.ts, test_web_mode.py |
| Web lookup free | Wikipedia public API (no key). Gemini Google Search grounding is NOT on the free tier. Covers encyclopedic content only | app/core/websearch.py; 8 of 10 test questions top result relevant |
| Web answers labelled external with URL and licence; not shown as lecture cites | Built; answer only from fetched passages, weak or unsupported answers abstain; passage numbers stripped | test_web_mode.py |
| 👍 saves the answer for that student only; 👎 stops reuse | Built: reuse needs the student's own 👍 on a similar question, never another student's | test_web_mode.py::test_thumbs_up_saves_the_answer_for_that_student_only |
| Real-model quality of web answers | NOT measured (no key available this run) | |
| Ask over several of the student's own lectures (sticky per chat) | Built: up to 4 extra lectures, checkbox picker, remembered per lecture and chat; own ready lectures only (others refused 404); no shared cache for multi-lecture answers; each cite carries lecture title and local number and opens that lecture's passage (with time if the transcript has one) | test_web_mode.py::test_multi_lecture..., lecture.spec.ts, screenshot w3b-ref-390.png |

## Phase 17: open images, AI images, FSRS, hybrid retrieval, hardening, probes

| Requirement | Status | Evidence |
|---|---|---|
| Open-licence images from Wikimedia Commons as DRAFT with credit | Built. CC0, PD, CC BY 3/4 and CC BY-SA 3/4 only; NC/ND refused; admin publishes | tests/test_commons_import.py, one real Commons call |
| AI-drawn images, labelled, per-image approval, daily cap | Built (Cloudflare Workers AI free allowance, 5 per day, label "AI-generated, not medically accurate"). Real call tested, medical accuracy NOT guaranteed | tests/test_ai_image.py |
| FSRS review scheduling (py-fsrs, MIT) with SM-2 fallback | Built; old cards bootstrapped; tested by unit tests only, NOT measured on real students | tests/test_fsrs.py, migration 0032 |
| Hybrid retrieval (words + bge-m3 embeddings) | Built; retrieval hit rate top 5: 22/26 before, 26/26 after on a small self-written set; real-model run showed no harm but is small and had provider errors | docs/O2_RETRIEVAL.md, backend/eval/o2, migration 0033 |
| Local Whisper | Measured, NOT viable on a 512 MB host (small model about 1 GB) | docs/O3_WHISPER.md |
| Uploads streamed to disk, PDF page/text/decompression caps, private-host block for AI base_url | Built and tested; DNS rebinding between check and request is not closed | tests/test_upload_streaming.py, tests/test_hardening_caps.py |
| Real-phone behaviour | NOT TESTED | docs/REAL_PHONE_CHECKLIST.md |
