# Notebook & Atlas audit — Phase A

**Repository:** `RFSBFBD/zaker-ma3y-upgrade` (private) — «نبراس» / Zaker Ma3y study platform
**Branch this audit was written on:** `feat/notebook-engine`, cut from `main` at `951241b`
**Date:** 2026-12-08
**Scope:** directive §2 (existing system audit) — frontend, backend, database, plus the security, performance and compatibility risks and the recommended implementation sequence.

## How this was produced (and what it is not)

Every statement below comes from reading the code on `main` at `951241b`, with the file and line that proves it. Nothing here is inferred from an older status document. Where a document and the code disagree, the code wins and the disagreement is written down.

Verified by reading: all of `backend/app/**` that touches notes, the scene, the library, auth, access and jobs; all of `backend/migrations/versions/*`; `web/src/app/pages/{notebook,note-canvas,stickers,inline-model,model-viewer,scene-utils,photo-labels}.ts`; `web/src/app/{api,app.routes,ds-tokens}.ts`; `backend/tests/**` for the notebook area; `render.yaml`, `backend/render-start.sh`, `.github/workflows/*`, `web/functions/api/[[path]].js`, `docs/{ARCHITECTURE,PRODUCTION_STATE,SECURITY_HARDENING_2026-12-08}.md`.

Not verified here, and therefore not claimed: anything about the running Render/Neon/Cloudflare deployment (this audit read the deploy config, it did not call the live services), real-device behaviour, and the visual quality of the notebook in a browser. The migration in Phase B was exercised on a throwaway PostgreSQL 16 instance created for this branch, never against production.

---

## 0. Verdict at a glance

| Area (directive §2) | State | Proof |
| --- | --- | --- |
| Angular application architecture | **Exists** | `web/src/app/app.routes.ts:9-33`, standalone components + signals throughout `web/src/app/pages/` |
| Notebook route & navigation | **Partial** — one route, no per-notebook URL | `web/src/app/app.routes.ts:21` (`/النوتبوك` only) |
| Notebook text editing | **Exists** (plain textarea, 20 000 chars) | `web/src/app/pages/notebook.ts:88-92`, `backend/app/api/notes.py:20` |
| Handwriting / drawing | **Partial** — raster only, no pressure, no vector | `notebook.ts:459-492`; no `e.pressure` or `pointerType` anywhere in `web/src` (grep, 0 hits) |
| Canvas editor with tools | **Partial** — 12 tools on a fixed 4:3 board | `note-canvas.ts:9`, `note-canvas.ts:27` |
| Infinite canvas / page mode | **Missing** | fixed `aspect-ratio:4/3` board, no pan/zoom: `note-canvas.ts:27`; "page" is CSS print only: `notebook.ts:175`, `notebook.ts:76` |
| Undo / redo | **Partial** — in memory, 30 steps, lost on reload | `note-canvas.ts:258-261` |
| Autosave | **Partial** — 600 ms debounce, last write wins, no version/conflict | `note-canvas.ts:391-398` |
| Sticker library | **Partial** — faculty emblems + admin library + own stickers | `notebook.ts:445-457`, `stickers.ts:75-155`, `backend/app/api/library.py:260-320` |
| Three.js integration | **Exists** | `three@^0.187.0` (`web/package.json`), `inline-model.ts:37-58`, `model-viewer.ts:45-63` |
| Model loading & disposal | **Partial** — disposal yes, one renderer per live model, no shared context | `inline-model.ts:43`, `inline-model.ts:55`, cap of 3: `note-canvas.ts:10,264` |
| 3D state inside the notebook | **Missing** — only `item_id` + z-order are stored | `backend/app/api/scene.py:90-91` |
| Model-anchored annotations | **Missing** | no structure/node/raycast code anywhere (`grep -ri "organism|anatomical|structure_map|atlas" backend/app web/src` → 0 hits) |
| Universal atlas domain model | **Missing** | same grep; `LibraryItem` is the only asset entity: `backend/app/models.py:308-331` |
| Asset pipeline (validation, versions, checksums, licence review) | **Partial** — licence + review states exist; no version, no checksum, header-only GLB check | `library.py:31-32`, `models.py:324-330` |
| FastAPI architecture | **Exists** | `backend/app/main.py:17-34` |
| Auth & CSRF | **Exists** | `backend/app/api/deps.py:80-99` |
| Ownership on notebook routes | **Exists** | `notes.py:57-61`, `scene.py:99-101`, `library.py:222-226` |
| Faculty isolation | **Exists for the library, partial elsewhere** | `library.py:222-231`, `scene.py:111`; notes only filter by subject when listing (`notes.py:88-89`) |
| Subscription/lock enforcement on notebook writes | **Not enforced** (only AI routes) | `student.py:142-148` (`require_ai`), no access check in `notes.py`/`scene.py`/`library.py` |
| Notebook persistence (versioned document) | **Missing** | `Note.scene` is one JSONB array, whole-array replace: `models.py:273`, `scene.py:97-121` |
| Concurrency control | **Missing** | `notes.py:153-163` and `scene.py:97-121` blind-overwrite; `Note.updated_at` exists but no client ever sends it (`notes.py:71`) |
| Database migrations | **Exists** — 37 files, single head `0038`, drift-checked in CI | `backend/migrations/versions/`, `backend/tests/test_zz_alembic.py:14-26` |
| AI that understands the notebook | **Partial** — text body only | `backend/app/learning/notereview.py:182` |
| Rate limiting on notebook routes | **Partial** — AI review only | `notes.py:290`, nothing on save |
| Audit trail for content changes | **Partial** — admin library actions only | `library.py:92,128,179,202,210,218` |

---

## 1. Frontend audit (Angular)

### 1.1 Architecture
Standalone Angular 22 components with signals, lazy `loadComponent` routes and a small hand-written API client. There is no NgRx-style store; each page holds its own signals. `Api` (`web/src/app/api.ts:85-120`) wraps `fetch`/XHR, attaches the CSRF header, retries uploads (3 attempts, growing pauses, `api.ts:78,91-107`) and maps error bodies to Arabic sentences (`api.ts:67-77`). This is a sound base to build on: the notebook editor does not need a new framework, it needs a document model.

### 1.2 Routes and navigation
`app.routes.ts:9-33` defines one notebook route, `الرئيسية`-adjacent, guarded by `authed`. There is no `/notebook/:id`, so a notebook cannot be linked, bookmarked, or restored from the browser's back button; the page keeps the open note in a signal (`notebook.ts:321`). English aliases exist for login/signup only (`app.routes.ts:14-16`), not for the app routes.

### 1.3 Notebook page (`notebook.ts`, 494 lines)
What exists and works: note list with search and tag chips (`notebook.ts:61-71`), title/tags/body editor (`:78-92`), paste-an-image (`:438-441`), image gallery with "make it a sticker" (`:158-169`), an AI review panel (`:180-202`), print (`:175`), and a "workspace" mode that pins the sheet (`:229-230`).

What it is not: a document editor. The body is a `<textarea maxlength="20000">` (`:90`), the drawing area is one 900×420 raster canvas (`:132`), and a drawing becomes a PNG blob uploaded as one image (`:488-492`). Typed text placed on that canvas is painted into the bitmap (`:476-486`) and is not recoverable as text afterwards. There is no selection, no per-element history, no autosave: saving is an explicit button (`:174`, `:390-403`) and "Saved" appears only after the server answers — that part is correct and must be preserved.

### 1.4 The board editor (`note-canvas.ts`, 399 lines) — the closest thing to the target editor
Twelve tools exist: `select, marker, pen, highlighter, eraser, text, arrow, rect, ellipse, frame, comment, sticker` (`note-canvas.ts:9`). Objects are stored as fractions of a fixed 4:3 board (`:27`), so a board looks the same on any screen — a good decision worth keeping.

Implemented: move (`:301-306`), resize (`:307-313`), two-finger pinch to scale (`:315-338`), frames that group their members and move together (`:299-304`), comment threads with replies and resolve (`:252-254`), a sticker dock with drag-to-place (`:344-366`), and undo/redo over whole-board snapshots (`:258-261`).

Missing against directive §3.2–3.5: pan/zoom and an unbounded canvas; page mode; rotation of any element; lock; copy/paste/duplicate; z-order control beyond `model3d` above/below (`:262`); alignment guides; multi-select marquee; keyboard shortcuts (no `keydown` handler on the board); pen pressure (`pointerType`/`pressure` unused). Undo keeps 30 snapshots in memory (`:258`) and is not persisted, so a reload loses history. Text edits are grouped into one undo step per 1.5 s burst (`:255`) — the right instinct, done client-side only.

### 1.5 Stickers (`stickers.ts`, 155 lines)
Two sources exist: the admin-curated library (`LibraryItem`) and the student's own stickers (`NoteImage.kind = 'sticker'`, `backend/app/api/notes.py:243-259`). Dragging a library item into a note **copies its bytes into `note_images`** (`library.py:305-320`), which is why every sticker is a per-student copy that counts against their quota (`notes.py:64-66`). Categories are free-text subject tags (`note-canvas.ts:203-205`); there is no category tree, no search box, no pagination.

The faculty emblems in `notebook.ts:341-351` are client-side SVGs serialised to PNG and uploaded as stickers (`:445-457`). They are decorative badges, not educational stickers, and they are not library items, so they carry no licence or attribution.

### 1.6 Three.js integration
`three@^0.187.0` and `@types/three` (`web/package.json`), imported lazily so the main bundle stays small (`inline-model.ts:37-40`, `model-viewer.ts:45-48`). Meshopt decoding is wired (`:40`, `:57`), models are centred and normalised to a unit box (`inline-model.ts:53-54`), orbit is bounded (`minDistance 1.2 / maxDistance 6`, pan disabled, `:50`), and disposal frees geometries, materials, the renderer and the context (`:55`). `nogl` falls back to the credited preview image (`:18-21`), which is also what prints (`:15`).

Weak points that matter for the atlas work: each live model creates **its own `WebGLRenderer`** (`inline-model.ts:43`) and the parent merely limits how many are live (`MAX_LIVE = 3`, `note-canvas.ts:10`, enforced at `:264`), so the app relies on a hand-maintained cap rather than a shared renderer or a render-on-demand scheduler. `model-viewer.ts:51` sets the drawing buffer once from `clientWidth` and never observes resizes. There is no raycasting, no node picking, no structure metadata and no camera persistence, so nothing today can anchor an annotation to a structure.

### 1.7 RTL, localisation, accessibility, responsive
`T` pipe and `dir="auto"` on user text (`notebook.ts:67-68,90`), Arabic-first routes, `ds-tokens.ts` + `ds.css` as the design system (tokens only, no ad-hoc colours in the board — `note-canvas.ts:12-16`). Accessibility: `aria-label` on tool buttons and canvases, `role="status"` on save state, `role="alert"` on errors. What is missing for the directive: a text/structure alternative for the 3D canvas (today it is `role="img"` with a label, `inline-model.ts:18`, `model-viewer.ts:22`), focus management inside the board, and reduced-motion handling. Responsive: media queries exist (`notebook.ts:256-264`), but the sticker/properties panels are not bottom sheets on mobile.

---

## 2. Backend audit (FastAPI)

### 2.1 Architecture
One FastAPI app, routers registered in `main.py:17-34`, dependencies for session/CSRF (`deps.py:80-99`), a Postgres-backed job queue with `SKIP LOCKED` (`backend/app/jobs/`), an Alembic tree run at container start (`backend/render-start.sh:10-11`), and a bounded agent/orchestration layer (`backend/app/orchestration/`) that already enforces per-run model-call limits, cost reservation under an advisory lock and idempotency keys. That machinery is an asset for the AI notebook phase: it is the place a notebook-aware agent must plug into rather than a second AI path.

### 2.2 Authentication and authorisation
argon2id passwords, hashed session tokens in httpOnly cookies, CSRF on every unsafe method (`deps.py:14,85-88`), same-origin check on login/signup (`deps.py:102-110`), admin dependency (`deps.py:96-99`). Ownership is enforced per route with the "same 404 for missing and someone else's" pattern (`notes.py:57-61`, `scene.py:99-101`). That pattern is consistent and must be reused by the new notebook API.

One gap worth a decision, not a patch: **subscription state is not enforced on notebook/library writes**. Only AI routes go through `require_ai` (`student.py:142-148`) and lecture ingestion checks `get_access` (`lectures/service.py:53-56`). A student whose trial ended can still create and save notes, scenes and stickers. The rule stated in `student.py:142-148` is "a locked account keeps its saved content readable but gets no AI work"; reading is intended, writing is undecided. This needs محمد's answer (see §12).

### 2.3 Faculty and subject isolation
The library is filtered by faculty on every student read and on every scene reference (`library.py:222-231`, `scene.py:111-113`), and tests cover the cross-faculty case (`backend/tests/test_scene.py:47-55`). Subjects are free-text tags on library items (`models.py:314`) and rows in `subjects` owned by a student (`models.py:53-58`); notes filter by subject only through the lecture join when listing (`notes.py:88-89`). There is no subject-level permission model beyond "this row belongs to this student", which is enough today because every subject is private to one student.

### 2.4 Notebook APIs today
| Route | Behaviour | Evidence |
| --- | --- | --- |
| `GET /api/notes` | returns every note **with its full scene and image list**, max 300, no pagination | `notes.py:69-72,99-103` |
| `POST /api/notes` | 20 000-char body, 300-note cap, quota-checked | `notes.py:141-150` |
| `PUT /api/notes/{id}` | blind overwrite of title/body/lecture/tags — no version, no `If-Match` | `notes.py:153-163` |
| `PUT /api/notes/{id}/scene` | replaces the **whole** object array (≤120 objects, ≤150 points per stroke, ≤6 models) | `scene.py:18-20,97-121` |
| `POST /api/notes/{id}/images` | PNG/JPEG/WebP by magic bytes, ≤1.5 MB, ≤10 per note | `notes.py:21-33,171-190` |
| `PATCH .../images/{id}/layout` | sticker x/y/scale/rot, clamped | `notes.py:210-219` |
| `PUT .../images/{id}/labels` | ≤20 named boxes, clamped | `notes.py:317-335` |
| `POST /api/notes/{id}/review` | AI review of the note **text**, 10/min, budget-gated | `notes.py:282-299` |
| `GET /api/my-stickers` | loads up to 200 image rows **including their bytes** to de-duplicate by sha256 | `notes.py:243-259` |

So: a working single-user scratchpad with server-side validation and clamping. It is not a document store: no version, no operations, no conflict detection, no idempotency, no history, no restore, no export/import, no pagination, and a hard 120-object ceiling.

### 2.5 Library and 3D asset APIs
Admin: create item (multipart), import from Wikimedia Commons, generate an AI illustration (5/day cap), publish, retire, delete, all audited (`library.py:50-218`). Licence is restricted to an allow-list of open licences, credit is required for the share-alike/attribution ones, source URL must be https (`library.py:22-24,61-73`). Publishing requires an admin and stamps `reviewed_by/reviewed_at` (`library.py:198-203`). Students see only `status == published` items of their faculty (`library.py:222-231`), and the built-in pack loads idempotently as drafts at deploy (`backend/app/library_pack.py:45-69`).

Gaps against directive §4.6: GLB validation is a 12-byte header + length check (`library.py:31-32`) — no node/mesh/texture/ext-reference inspection, no complexity limits; there is **no asset version, no sha256 stored, no thumbnail generation** (the preview is an admin-supplied image), no organism/system/structure entities, no scene composition, and the model bytes live in a Postgres `LargeBinary` column (`models.py:323`) with a 1.5 MB cap (`library.py:26`).

### 2.6 AI, jobs, storage, rate limits, logging
AI: provider router with failover, encrypted keys, per-call logs (`orchestration/*`, `models.py:344-398`); the note review sends the note text as untrusted data with prompt-injection flagging (`learning/notereview.py`, surfaced at `notebook.ts:189-194`). It reads **only** `note.body` (`notereview.py:182`) — drawings, stickers, images, 3D models and annotations are invisible to it.

Jobs: durable queue, idempotency keys, stale-job recovery (`backend/app/jobs/`). Storage: lecture originals are converted then deleted (`docs/ARCHITECTURE.md`), but note images and library assets are stored as bytes in Postgres (`models.py:292,322-323`) with a local `/data/media` volume for in-flight uploads (`render.yaml:48-49`). Rate limiting: Postgres sliding windows (`rate_events`, `models.py:170-174`) applied to login/signup/upload/ask and the note review; **not** applied to note or scene saves, which are the endpoints a runaway autosave loop would hammer. Logging: `audit_log` for admin content actions, `error_log` for student-facing failures, `ai_call_log` per model attempt; no audit trail of notebook document changes (there is nothing versioned to audit yet).

---

## 3. Database audit

### 3.1 Schema and migrations
37 Alembic revisions, one head: `0038` (verified by walking `down_revision` across `backend/migrations/versions/`). Revision `0035` does not exist on purpose — `0036` says so in its own header and chains `0034 → 0036`. CI runs a real `alembic upgrade head` on an empty database and compares it to the SQLAlchemy metadata (`backend/tests/test_zz_alembic.py:14-26`), so model/migration drift fails the build. The rest of the suite builds the schema with `create_all` (`backend/tests/conftest.py:30-37`) against a real PostgreSQL 16 started by `pgserver`, not SQLite.

Notebook-related objects: `notes` (`0004_notebook.py:16-27`), `note_images` (`0004:28-41`, plus `attribution`/layout in `0006:17-19`, `labels` in `0007:14-15`), `library_items` (`0006:20-44`), `notes.scene` JSONB (`0019_note_scene.py:16`), `users.my_subjects` JSONB (`models.py:34`).

### 3.2 Ownership and relations
`users → subjects → lectures` with `ON DELETE CASCADE`; `notes.user_id → users CASCADE`, `notes.lecture_id → lectures SET NULL` (`models.py:264-275`); `note_images.note_id → notes CASCADE` (`models.py:278-293`). Deleting a lecture keeps the note and drops the link — the right choice for a learning record.

### 3.3 What does not exist
No table holds a notebook document, a document version, an operation log, an asset version, a checksum, a node/structure map, an organism, a system, a scene, a scene layer, a structure relationship, an annotation, a specialist review, or an asset licence beyond the six columns on `library_items`. A grep for `organism|anatomical|structure_map|atlas|node_map|scene_layer` across `backend/app` and `web/src` returns nothing.

### 3.4 Indexing and retrieval
`notes` is indexed on `user_id` only (`0004:27`); the list query orders by `updated_at desc` over all of a student's notes with no composite index (`notes.py:90`). `note_images` is indexed on `note_id` and `user_id` (`0004:40-41`). `my-stickers` scans up to 200 rows with their blobs (`notes.py:247-253`). `library_items` has a unique `pack_key` and an index on `status` (`0006:43-44`); faculty/subject filtering happens in a JSONB `contains` predicate (`library.py:229-231`) with no GIN index.

### 3.5 Binary data
`note_images.data` and `library_items.preview`/`model` are `LargeBinary` in Postgres (`models.py:292,322-323`). That is acceptable for 1.5 MB note photos; it is the wrong place for reviewed atlas assets, which are the one class of file that will grow with every faculty and every revision. Directive rule 6 forbids large 3D assets in notebook JSON and §4.6 forbids indefinite growth of Postgres binary columns; today the assets are in the database, and the notebook references them by id only (`scene.py:90-91`), which is the correct half of the design.

---

## 4. Missing functionality, mapped to the directive's phases

| Directive phase | Present today | Missing |
| --- | --- | --- |
| B — document model & editor | scene array, 12 tools, snapshot undo, 600 ms autosave | versioned schema, per-element ids/timestamps/refs, operations, conflict detection, retry, offline recovery, restore, export |
| C — infinite canvas & page mode | fixed 4:3 board, print CSS | pan/zoom, unbounded space, page sizes/backgrounds/numbering, mode conversion, PDF export |
| D — atlas domain model & asset pipeline | `library_items` with licence + review states | domain/faculty/organism/variant/system/structure/scene/layer/mapping/review/licence entities, asset versions, checksums, thumbnails, deep GLB validation, object storage |
| E — 3D inside the notebook | live inline model, drag-to-place, z-order, snapshot-to-sticker | persisted camera/selection/visibility, pinned views, asset version pinning |
| F — annotations | canvas shapes and comments | structure-anchored annotations with stable node refs and local coordinates, surface markup, unresolved-annotation handling |
| G — sticker system | library dock, own stickers, per-note copies | categories/search, instance-vs-asset separation, shared WebGL for 3D stickers |
| H — AI notebook intelligence | note-text review, source-mode toggles elsewhere in the app | notebook extraction/indexing, element-level citations, selected-structure context, OCR of handwriting, flashcards/quizzes from the notebook |
| I — faculty catalogs & admin workflow | faculty ids, publish/retire, audit log | organism/system catalogs per faculty, scene composition UI, structure mapping review, deprecation |
| J — security & performance | ownership, CSRF, upload sniffing, quota locks | notebook-route rate limits, document-size limits, conflict safety, renderer budget, list pagination |
| K — tests & docs | 91 files under `backend/tests`, 20 Angular spec files, migration drift test | notebook document tests, concurrency tests, cross-account notebook tests, atlas tests, the nine docs in §14 |

---

## 5. Architecture weaknesses

1. **The persisted format is the component's internal state.** `SceneObj` in `web/src/app/api.ts:321` is both the TypeScript interface and the database row (`notes.scene`), with `x/y/w/h` as fractions of a 4:3 board. Directive §3.1 forbids exactly this: the document schema must be independent of Angular. Any second client (or the AI indexer) would have to re-implement the board's conventions.
2. **Whole-document replacement with no version.** `PUT /scene` and `PUT /notes/{id}` overwrite everything (`scene.py:97-121`, `notes.py:153-163`). Two tabs, a retried request after a timeout, or a phone that wakes up late all silently destroy the newer state. This is the single most damaging defect for a "persistent learning environment".
3. **Undo lives only in RAM.** `note-canvas.ts:258` keeps 30 snapshots; a refresh loses them, and the server has no history to restore from. Directive §3.5 and §8 both require otherwise.
4. **Assets are copies, not references.** A library sticker is copied into every note that uses it (`library.py:305-320`), so the same asset is stored N times and a licence correction on the library item does not reach the copies (only the credit line text is copied, `library.py:316-317`).
5. **One renderer per model.** `inline-model.ts:43` plus a hard cap of 3 (`note-canvas.ts:10`). This will not survive a comparison layout with six models, and it is the opposite of the shared-rendering architecture directive §6.3 asks for.
6. **The atlas has no domain model.** Everything is a `library_items` row with free-text subject tags (`models.py:308-331`). A faculty is not an anatomical system, a GLB is not a scene, and neither can express "this node is the left ventricle" — so annotations, structure search and faculty catalogs cannot be built on it without a schema change.
7. **The list endpoint returns documents.** `GET /api/notes` ships every note's scene and image list (`notes.py:69-72`), which is fine at 20 notes and a payload problem at 300 with 120 objects each.

## 6. Security risks

| # | Risk | Severity | Evidence |
| --- | --- | --- | --- |
| S1 | No conflict control = silent data loss (integrity, not confidentiality) | High | `notes.py:153-163`, `scene.py:97-121` |
| S2 | Locked/expired accounts can still write notebook content; only AI is gated | Medium (needs product decision) | `student.py:142-148` vs `notes.py` (no access check) |
| S3 | No rate limit on note/scene writes, so a looping client can burn quota and DB | Medium | `notes.py:290` is the only limit in that router |
| S4 | GLB accepted on a 12-byte header: a crafted file reaches every student's browser | Medium-High | `library.py:31-32` |
| S5 | Assets served from the app origin with `sandbox` CSP (`library.py:27-28`), not from a separate asset host | Low-Medium | same |
| S6 | Document size is bounded only by the 120-object/20 000-char caps; a new richer schema without a byte cap would allow a memory/JSONB bomb | Medium (a risk for Phase B, not a current bug) | `scene.py:18-20` |
| S7 | Note images and library models sit in Postgres, so a database backup/leak exposes student drawings | Low-Medium | `models.py:292,322-323` |
| S8 | No audit trail of notebook document changes (nothing is versioned) | Medium for a learning record | `library.py` audits admin actions only |

Everything else in the notebook area held up under reading: ownership is checked on every route, images are validated by magic bytes and never by the client's claim (`notes.py:25-33`), SVG/HTML uploads are refused (`test_notes.py:50-52`), served images carry `nosniff` + `sandbox` (`notes.py:199-200`), and CSRF is required on all unsafe methods.

## 7. Performance risks

| # | Risk | Evidence |
| --- | --- | --- |
| P1 | List endpoint returns full scenes for up to 300 notes | `notes.py:69-72,90` |
| P2 | `my-stickers` loads up to 200 blobs per call to hash them | `notes.py:247-256` |
| P3 | Whole-scene PUT on every 600 ms of interaction; payload grows with the document | `note-canvas.ts:391-398` |
| P4 | One WebGL context per live model, capped by hand at 3 | `inline-model.ts:43`, `note-canvas.ts:10` |
| P5 | Model bytes streamed from Postgres through the API on every open; no CDN, no immutable cache (only `max-age=3600`) | `library.py:27-28,276-281` |
| P6 | `library` faculty filter uses JSONB `contains` with no GIN index | `library.py:229-231` |
| P7 | No pagination anywhere in the notebook area | `notes.py:99-103`, `library.py:260-267` |

## 8. Compatibility risks

- **Legacy data.** Every existing note keeps its `body` + `scene` JSONB. A new document model must not require rewriting them; the bridge has to be a one-way import that leaves the old rows untouched (`models.py:264-293`).
- **Existing clients.** `SceneObj` is embedded in the shipped Angular build; changing the meaning of `x/y/w/h` or of `item_id` breaks deployed front ends that talk to a newer API.
- **Migration ordering.** `render-start.sh:11` runs `alembic upgrade head` at container start on the production database, so any new revision must be additive and must not block the boot (`render-start.sh:6` uses `set -e`). A failing migration means the service does not start.
- **Free-tier limits.** Render Free 0.1 CPU/512 MB and Neon Free (1 GB) make document size and per-request memory real constraints (`docs/PRODUCTION_STATE.md`, "Free-tier limits").
- **Angular/three versions.** Angular 22 with TypeScript 6 and `three@0.187` are current; adding an editor library is a stack change that needs the justification the directive requires.

---

## 9. Recommended implementation sequence

His order is: Audit → Notebook Engine → 3D Integration → Sticker System → AI → Security/Performance/Release. I recommend keeping that product order, with **two insertions inside the Notebook Engine phase** and **one piece of the atlas schema pulled forward**. Nothing is reordered for preference; each change removes a rewrite that would otherwise land on the same files twice.

**A. Phase A — this audit.** Done.

**B1. Notebook Engine, part 1: the document model and its persistence (this branch).**
A versioned, client-independent document schema (`nibras.notebook/v1`), a persistence API with optimistic concurrency and idempotent saves, an additive migration, and a rollback plan. No editor UI.
*Why first:* every later phase writes into this format — the editor (B2), 3D state (E), annotations (F), stickers (G) and the AI index (H). Building the editor first would bake `SceneObj`'s conventions into the database, which is precisely the failure directive §3.1 forbids, and would force a second, breaking migration later.

**B2. Notebook Engine, part 2: editor, tools, undo/redo, autosave, page mode.**
Vector strokes with pressure, an operation-based history, autosave against the versioned API (conflict UI, retry, local recovery), infinite canvas + page mode, export.
*Why here:* it is the same phase he asked for; the split is internal so that the API can be reviewed and tested before the UI depends on it.

**B3. Asset storage boundary — pull forward from Phase D.**
An object-storage adapter for atlas assets and note images behind the existing library API, with sha256, versions and thumbnails; Postgres keeps metadata only.
*Why before 3D integration:* Phase E persists asset id + version into the document. If assets still live in a `LargeBinary` column with no version when E lands, the notebook will pin "version 1" of something that has no version, and the annotation-integrity rule in §5.4 (flag annotations when the asset changes) becomes unimplementable. The adapter is additive and does not change the stack: it is a storage interface plus a migration of existing bytes, and it can be implemented against the local volume first and a bucket later.

**C. 3D integration inside the notebook** — camera/selection/visibility state per element, pinned views, then canvas annotations, then structure-anchored annotations.

**D. Universal atlas domain model** (organism/system/structure/scene/mapping) with the structure ids that F depends on. F cannot be built before it: an annotation anchored to "the structure" needs a structure to point at.

**E. Sticker system** (categories, search, instance/asset separation, shared WebGL renderer for 3D stickers).

**F. AI notebook intelligence** (extraction/indexing per element, citations to elements, selected-structure context, OCR as a reviewable layer).

**G. Security, performance and release hardening** — including the S/P items above and the tests in §13 of the directive.

**Justification summary for the change:** the only reordering is (i) splitting his Notebook Engine into schema-then-editor, (ii) moving the asset storage boundary ahead of 3D integration, and (iii) making the atlas structure model a hard dependency of annotations. All three prevent a second breaking change to the document schema, which is the most expensive thing to redo once students have data in it. The visible product order he asked for is unchanged.

## 10. Definition of done (§16) — where we stand today

Nothing in §16 can be ticked with evidence today. Notebook creation/typing/drawing/highlight/erase work but undo/redo is volatile and there is no version history; infinite canvas and page mode do not exist; 3D insertion exists but its state is not saved; no annotation can be anchored to a structure; AI sees text only; cross-account isolation is tested for notes (`test_notes.py:24-42`) but not for a document API that does not exist yet. This is the honest baseline the later phases must move.

## 11. What Phase B (this branch) delivers, and what it deliberately does not

Delivered: the `nibras.notebook/v1` schema with server-side validation, the persistence API (`/api/notebooks`), optimistic concurrency + idempotent saves, version history with restore, an additive migration `0039` with a written rollback plan, tests, and `docs/NOTEBOOK_DOCUMENT_SCHEMA.md`.

Not delivered, on purpose: no editor UI, no change to the existing `/api/notes` routes or their data, no asset storage migration, no atlas entities, no 3D state inside the schema beyond an asset reference (the schema reserves the fields, the behaviour lands in Phase E). The migration is **not** applied to production and must not be until it is reviewed.

## 12. Decisions needed from محمد (answer any one and I proceed)

1. **Locked accounts and notebook writes.** Today a locked account can still save notes; only AI is blocked. Should a locked account be able to keep writing (read + write, no AI), or should notebook writes stop when the trial ends? This changes `require_ai`-style gating on the notebook API.
2. **Notebook ownership of the old notes.** Should existing notes be imported into the new document format automatically (one-way, old rows untouched), or should the new notebook be a separate workspace and the old notes stay a legacy tab? The second is safer; the first is what a student would expect.
3. **Asset storage.** Is a Cloudflare R2 bucket acceptable for atlas assets and note images (same account as Pages, no new vendor, free tier), or should it stay on a local volume until the VPS move?

## 13. Evidence index (files read for this audit)

Backend: `app/main.py`, `app/models.py`, `app/api/{notes,scene,library,deps,student}.py`, `app/access/service.py`, `app/faculties/registry.py`, `app/library_pack.py`, `app/learning/notereview.py`, `app/lectures/service.py`, `migrations/versions/0001,0004,0006,0007,0019,0034,0036,0038`, `tests/conftest.py`, `tests/test_notes.py`, `tests/test_scene.py`, `tests/test_zz_alembic.py`, `pyproject.toml`, `render-start.sh`, `Dockerfile`.
Frontend: `web/src/app/{api,app.routes,ds-tokens}.ts`, `web/src/app/pages/{notebook,note-canvas,stickers,inline-model,model-viewer,scene-utils,photo-labels}.ts`, `web/package.json`, `web/functions/api/[[path]].js`, `web/src/app/pages/*.spec.ts` (count and coverage of the notebook area).
Ops/docs: `render.yaml`, `.github/workflows/{ci,pages,render-image}.yml`, `docs/{ARCHITECTURE,PRODUCTION_STATE,SECURITY_HARDENING_2026-12-08}.md`.
