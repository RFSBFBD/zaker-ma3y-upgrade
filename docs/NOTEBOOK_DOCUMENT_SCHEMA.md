# Notebook document schema v1 and its persistence API

Status: **design + backend only**, on branch `feat/notebook-engine`. No editor UI, no change to the
existing `/api/notes` routes, and the migration has **not** been applied to any shared database.
Everything below is what the code does today, not what it is meant to do later; the last section
lists what is deliberately still missing.

Code: `backend/app/notebook/schema.py` (format + validation), `backend/app/notebook/service.py`
(rules), `backend/app/api/notebooks.py` (HTTP), `backend/migrations/versions/0039_notebook_engine.py`.

## 1. Why a new format instead of `notes.scene`

`notes.scene` (`backend/app/api/scene.py:97-121`) is the board's internal state: a JSON array of
objects whose `x/y/w/h` are fractions of a 4:3 board, with no element timestamps, no document
version, no history, and a whole-array replace that silently overwrites a newer state. It is good
enough for a scratchpad and is the wrong foundation for a persistent learning record, a 3D atlas
annotation layer or an AI index — all of which need stable element ids, a version, history and a
format that does not depend on one Angular component.

The new format lives **next to** it. Existing notes keep working untouched; the notebook is a new
resource (`/api/notebooks`) with its own tables.

## 2. The document

```json
{
  "schema": "nibras.notebook/v1",
  "schema_version": 1,
  "mode": "canvas",
  "page": null,
  "elements": [ ... ],
  "assets": [ {"kind": "library_asset", "id": 12, "version": 1} ],
  "meta": {"title_hint": "..."}
}
```

* `schema` is a fixed id. Any other value is refused (`invalid_document`) — a client cannot write a
  format the server does not know.
* `mode` is `canvas` or `page`. In `page` mode a `page` object is filled in (size, dimensions in
  points, background, margin) if the client omits it.
* `elements` are independent objects, capped at 2 000.
* `assets` declares the document-level asset references (used by the asset and AI layers).
* `meta` holds a few scalars only; no nesting, no long strings.

### 2.1 Element

```json
{
  "id": "el_7f3a",
  "type": "stroke",
  "geometry": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.2, "rotation": 0, "scale": 1},
  "z": 4,
  "locked": false,
  "group_id": null,
  "content": {"points": [[0.1,0.2,0.6],[0.11,0.21,0.55]], "color": "#1b1b1f", "width": 2.5, "alpha": 1},
  "style": {"opacity": 1},
  "refs": [],
  "created_at": "2026-12-08T16:00:00+00:00",
  "updated_at": "2026-12-08T16:00:00+00:00",
  "owner_id": 42
}
```

* `id`: `[A-Za-z0-9_-]{1,40}`, unique inside the document (`invalid_document` otherwise).
* `geometry`: fractions of the board or page, `0 ≤ x,y`, `w,h > 0`, and `x+w ≤ 1`, `y+h ≤ 1`
  (`invalid_document` if it leaves the surface). `rotation` is degrees, `-180..180`. `scale` is
  `0.05..20`. Fractions are what makes a notebook open identically on a phone and a laptop, and they
  are the one convention worth keeping from the current board.
* `z`: integer layer order. `locked` and `group_id` exist so the editor can lock and group without a
  second schema change.
* `content`: type-specific, `extra="forbid"` (an unknown key is a refusal, not silently dropped).
* `style`: typography and colour only.
* `refs`: up to 20 pointers to `library_asset` / `note_image` / `lecture` / `medical_source`.
* `created_at` / `updated_at`: ISO timestamps per element.
* `owner_id`: **filled by the server** from the session. A client that sends a different value is
  refused (`owner_mismatch`).

### 2.2 Element types and what each must carry

| type | required content | notes |
| --- | --- | --- |
| `text`, `heading`, `paragraph`, `list`, `sticky`, `card`, `table`, `reference`, `lecture_excerpt` | `text` (non-empty) | ≤ 20 000 chars |
| `stroke`, `highlighter`, `arrow`, `line` | `points` (≥ 2 points, 2 or 3 numbers each) and `width` | third number is pen pressure; 3D is not stored here |
| `shape` | `color` | rect/ellipse style comes from `style` |
| `image`, `sticker` | at least one `refs` entry of kind `library_asset` or `note_image` | the bytes never travel inside the document |
| `model3d`, `model_scene` | `content.asset_id` **and** `content.asset_version` | optional `camera`, `structure`, `systems`, `hidden`, `isolated` are stored now and interpreted in phase E |

`content.meta` is a flat map of short scalars for forward-compatible extras; nesting and long
strings are refused.

### 2.3 Two rules the server enforces, not trusts

1. **No binary payloads.** Every string in the document is scanned: a `data:` URI, or any
   base64-looking string of 2 048+ characters, is refused with `inline_binary_not_allowed`. A 3D
   asset is an `asset_id` + `asset_version`; an image is a `note_image` ref. This is directive rule 6
   made mechanical.
2. **Bounded documents.** Serialised size ≤ 1 500 000 bytes, ≤ 2 000 elements, ≤ 4 000 points per
   stroke, ≤ 20 refs per element, ≤ 500 declared assets. One document cannot become a JSONB bomb.

### 2.4 Limits (constants in `schema.py`)

| constant | value | reason |
| --- | --- | --- |
| `MAX_DOC_BYTES` | 1 500 000 | one request body, one JSONB row; Render Free has 0.1 CPU / 512 MB |
| `MAX_ELEMENTS` | 2 000 | a real notebook page count, not a whiteboard export |
| `MAX_TEXT` | 20 000 | same ceiling the notes API already uses |
| `MAX_POINTS` | 4 000 | a long freehand stroke, not a trace of a photo |
| `MAX_REFS` / `MAX_ASSETS` | 20 / 500 | keeps asset permission checks bounded |

## 3. The persistence API

All routes are under `/api`, need a session cookie and, for unsafe methods, the CSRF header — the
same dependencies as every other student route (`backend/app/api/deps.py:80-89`).

| Method & path | Body | Answer |
| --- | --- | --- |
| `POST /api/notebooks` | `{title?, subject_id?, lecture_id?, mode?, document?}` | `201` notebook card **with** document, `version: 1` |
| `GET /api/notebooks?limit&cursor` | — | `{items: [card…], next_cursor}` — **no documents** |
| `GET /api/notebooks/{id}` | — | card **with** `document` |
| `PUT /api/notebooks/{id}` | `{base_version, request_id, document}` | `200` card with the new version, or `409` (below) |
| `GET /api/notebooks/{id}/versions?limit` | — | `{items: [{version, doc_bytes, element_count, request_id, created_at, created_by}]}` |
| `GET /api/notebooks/{id}/versions/{n}` | — | that revision's document |
| `POST /api/notebooks/{id}/restore` | `{version, base_version, request_id}` | `200` new version whose content is the old one |
| `DELETE /api/notebooks/{id}` | — | `204`, soft delete |

Card shape: `{id, title, subject_id, lecture_id, mode, version, schema_version, faculty_id,
doc_bytes, element_count, created_at, updated_at}`.

Refusals use one shape — `{"detail": {"code": "...", "message": "..."}}` — so the client can switch on
the code. Codes: `notebook_not_found` (404, also used for someone else's notebook),
`version_conflict` (409), `quota_exceeded` (409), `too_many_notebooks` (409), `rate_limited` (429),
`invalid_document` / `inline_binary_not_allowed` / `string_too_long` / `asset_not_visible` /
`image_not_owned` / `lecture_not_found` / `source_not_published` / `asset_version_unknown` /
`bad_request_id` / `bad_cursor` / `bad_title` / `subject_not_found` (422), `version_not_found` (404).

### 3.1 Saving: version, conflict, replay

* The client sends the version it edited as `base_version`.
* The row is locked (`SELECT … FOR UPDATE`), so two concurrent saves are serialised by the database,
  not by hope.
* If `base_version` is not the stored `doc_version`, the answer is `409` with
  `{"code": "version_conflict", "current_version": n, "document": {...}}` and **nothing is written**.
  The client shows the conflict and decides (keep mine / take theirs / merge) — it can never
  overwrite a newer revision by accident.
* `request_id` (`[A-Za-z0-9_-]{8,64}`) makes a retry safe: a replay of the last applied request
  returns the stored state with no new version and no history row.
* A save whose document is byte-identical to the stored one is a no-op: no version bump, no history
  row. That keeps a 600 ms autosave from filling history with duplicates.
* Saves are rate limited at 240/minute per student — a debounced autosave is a handful per minute;
  this stops a loop, not a student.

### 3.2 History and restore

Every accepted change writes one append-only row in `notebook_versions`. `restore` reads an old
revision and saves it as a **new** version; earlier versions are never rewritten or deleted, so a
student's record cannot be quietly destroyed by a restore. Deleting a notebook is a soft delete
(`deleted_at`): it leaves the list, stops counting toward quota, and stays recoverable.

### 3.3 Ownership, faculty and asset checks

* Every query filters on `owner_id`; a notebook that belongs to someone else answers `404`, the same
  answer a missing one gives.
* `subject_id` and `lecture_id` must belong to the same student (`subject_not_found`,
  `lecture_not_found`).
* Referenced library assets must be **published** and visible to the student's faculty
  (`asset_not_visible`), the same rule the library and scene APIs already apply.
* `note_image` refs must be the student's own images (`image_not_owned`).
* `medical_source` refs must be published (`source_not_published`) — an unreviewed reference is never
  quotable, per directive rule 8.
* `asset_version` other than `1` is refused (`asset_version_unknown`) until the asset pipeline stores
  real versions. The field exists in the format now so the editor can write it from day one; the
  server refuses a pin it cannot verify rather than storing a number it does not honour.

### 3.4 Quota

A notebook's serialised size counts toward the student's storage quota, exactly like note text and
note images (`backend/app/lectures/storage.py`, `usage()`), and a soft-deleted notebook stops
counting. Creating or growing a document is checked under the same per-user advisory lock the rest of
the quota code uses.

## 4. Migration `0039_notebook_engine`

Adds two tables and nothing else: `notebooks`, `notebook_versions`, their indexes and unique
constraints. No column on `users`, `subjects`, `lectures`, `notes`, `note_images` or `library_items`
is added, altered or rewritten, and no row is touched.

**Verified on a throwaway PostgreSQL 16 instance (created for this branch, never production):**

```
alembic upgrade head      -> ok, revision 0039, both tables present
alembic downgrade 0038    -> ok, both tables gone, users and notes intact, revision 0038
alembic upgrade head      -> ok, revision 0039, tables empty
```

The repo's own drift test (`backend/tests/test_zz_alembic.py`) also runs a real `alembic upgrade
head` on an empty database and compares the result to the SQLAlchemy models: it passes with this
migration, which proves the migration and `models.py` describe the same schema.

### 4.1 Rollback plan

1. **Schema.** `alembic downgrade 0038` drops `notebook_versions` then `notebooks`. Nothing else is
   affected; the application keeps working (an older build never queries these tables).
2. **Data.** The rows in these two tables are new data only. If they must survive a rollback, export
   them first and restore after re-upgrading:
   ```
   pg_dump --data-only -t notebooks -t notebook_versions > notebooks_backup.sql
   # … rollback …
   psql "$MSP_DATABASE_URL" < notebooks_backup.sql
   ```
   A downgrade **does** delete notebook documents and their history created after the deploy. That is
   acceptable only while the feature is dark (no student has a notebook yet) and is the reason the
   migration is reviewed before it is deployed.
3. **Application.** Rolling the container image back does not undo the migration
   (`backend/render-start.sh:11` runs `alembic upgrade head` on boot; a rollback image simply runs an
   older app against the newer schema). Deploy schema and feature separately.
4. **Verification after a rollback.** `select version_num from alembic_version` → `0038`;
   `select count(*) from information_schema.tables where table_name in ('notebooks','notebook_versions')`
   → `0`; `GET /api/ready` reports the schema revision.

### 4.2 Deploy order (when it is approved)

Migration first, on its own deploy, with the feature flag dark (no UI, no client calling the new
routes). Confirm `/api/ready` shows `0039`, confirm the old flows still pass, then ship the client.
`render-start.sh` uses `set -e`: a failing migration stops the service from starting, which is the
correct failure mode but must never be discovered in production — hence the local upgrade/downgrade
run above.

## 5. What is deliberately not here yet

| Not implemented | Where it lands | Why it is not faked now |
| --- | --- | --- |
| Editor UI, infinite canvas, page mode, vector strokes, operation-level undo | Phase B2 | the format had to exist and be reviewed first |
| Asset versions, checksums, object storage, thumbnails, deep GLB validation | Phase B3/D | `asset_version` is stored and refused when unverifiable rather than pretended |
| Pinned views shared between elements, `systems` and `isolated` | later | `camera`, `structure` and `hidden` are read by the viewer now; `systems` and `isolated` are still stored and not interpreted |
| Structure-anchored annotations | done: `content.annotations[]` with `structure_id`, `mesh` and `point` (section 4) | shipped with the atlas structure model, not before it |
| Notebook indexing for the AI, element-level citations | Phase H | the document is the input; the pipeline is not built |
| Importing legacy `notes` into the new format | after the owner decides (audit §12) | it is a data migration with a product decision attached |
| Pruning old versions | later, with a retention policy | history is cheap now and losing it silently is worse than keeping it |

## 6. Tests

`backend/tests/test_notebook_engine.py` — 35 tests, all run against a real PostgreSQL 16:

| test | proves |
| --- | --- |
| `test_create_read_save_bumps_version_and_keeps_history` | create/read/save, version bump, both revisions kept, unchanged document is a no-op |
| `test_stale_save_is_refused_with_the_server_document` | 409 conflict, server document returned, stored state untouched |
| `test_replayed_request_id_does_not_create_a_second_version` | idempotent retry: one version, one history row |
| `test_other_student_gets_404_and_anonymous_is_refused` | ownership on read/save/delete/list/versions, CSRF required |
| `test_invalid_documents_are_refused` (9 cases) | wrong schema id, unknown type, empty text, geometry outside the board, duplicate ids, image without ref, model without asset version, `data:` URI, base64 payload |
| `test_document_size_and_element_count_are_capped` | element cap and text/size caps |
| `test_library_asset_must_be_published_and_of_my_faculty` | draft refused, published allowed, another faculty refused, unverifiable asset version refused |
| `test_note_image_refs_must_be_the_students_own` | an image that is not theirs is refused |
| `test_restore_writes_a_new_version_and_never_rewrites_history` | restore appends; old revisions stay readable; unknown version is 404 |
| `test_delete_is_soft_and_stops_counting_toward_quota` | soft delete, quota released, history kept |
| `test_quota_is_enforced_on_create` | `quota_exceeded` |
| `test_list_never_ships_the_documents_and_pages` | list has no documents, cursor paging, bad cursor refused |

Regression runs on the same machine (all green): `test_notes.py`, `test_notes_tags_video.py`,
`test_scene.py`, `test_note_stickers.py`, `test_library.py` (36 passed), `test_account.py`,
`test_quota_requests.py`, `test_note_review.py`, `test_commons_import.py`, `test_api.py` (31 passed),
`test_security_audit.py`, `test_injection.py`, `test_hardening_caps.py` (30 passed), and
`test_zz_alembic.py` (migration/model drift).

Run them with:

```
cd backend && python -m pytest -q tests/test_notebook_engine.py tests/test_zz_alembic.py
```

The full suite needs `ffmpeg` (CI installs it) for the audio tests; the notebook tests do not.

### Version 2: pages

```json
{
  "schema": "nibras.notebook/v1",
  "schema_version": 2,
  "mode": "page",
  "page": {"size": "a4", "width_pt": 595, "height_pt": 842, "background": "ruled", "margin_pt": 36},
  "pages": [
    {"id": "p1", "size": "a4", "width_pt": 595, "height_pt": 842, "background": "ruled", "margin_pt": 36,
     "elements": [{"id": "e1", "type": "text", "geometry": {"x": 0.12, "y": 0.1, "w": 0.76, "h": 0.12},
                   "content": {"text": "الجهاز القلبي"}}]}
  ],
  "elements": []
}
```

A page block carries its own `elements`. The rules the server enforces:

| Rule | Refusal |
| --- | --- |
| version 2 keeps elements inside pages, never at the top level | `elements_belong_to_pages` |
| `pages` is only allowed with `schema_version: 2` | `pages_need_schema_version_2` |
| board mode is exactly one page | `canvas_has_one_page` |
| an element id is unique across the whole document, not per page | `duplicate_element_id` |
| at most 100 pages, and the per-document element cap still applies across all pages | `document_too_large` |
| version 1 documents stay valid and are read as a single page | n/a |

Everything that walks a document goes through `NotebookDocument.iter_elements()`: reference checks, element
counts, owner stamping and asset pins therefore cover every page, and a v1 document keeps working because its
top-level `elements` are the one page.

Why a page block rather than a flat list with a `page` field on each element: adding, duplicating or deleting a
page is then one block changing, and a page can be deleted on its own without rewriting the coordinates of every
element after it.

New tests in `tests/test_notebook_engine.py`:

| Test | What it proves |
| --- | --- |
| `test_version_two_reads_every_page` | `iter_elements()` and the element count cover all pages |
| `test_version_two_refuses_top_level_elements` | `elements_belong_to_pages` |
| `test_the_same_element_id_on_two_pages_is_refused` | `duplicate_element_id` across pages |
| `test_the_board_stays_one_page` | `canvas_has_one_page` |
| `test_version_one_documents_are_still_valid_and_are_one_page` | backward compatibility |
| `test_pages_without_version_two_are_refused` | `pages_need_schema_version_2` |
| `test_pages_round_trip_through_the_api_and_keep_their_own_elements` | a save and a read keep each page's elements apart |

### Element additions for stickers and the atlas

| Field | Where | Rule |
| --- | --- | --- |
| type `sticker` | element | an image element that also carries a credit line in `content.meta.attribution` |
| type `sticker3d` | element | a model element: `content.asset_id` and `asset_version` are required, inline points are refused, and it carries `camera`, `structure` and `structure_id` |
| `content.structure` | model elements | the raw mesh name the model reported, up to 80 characters |
| `content.structure_id` | model elements | the atlas key: lowercase, dots for nesting (`heart.atrium`). Refused if it is not a key shape, so a mesh name cannot be mistaken for one |

Both sticker types keep their asset reference in `refs` (kind `upload`), which is what the missing-asset check and
the asset pins read, exactly like images and models.

### Annotations in the document

| Field | Where | Rule |
| --- | --- | --- |
| type `annotation` | element | a note pinned to a page region; `content.text` is required and is what the note says |
| `content.annotations[]` | model elements | notes on structures, up to 200 per element |
| `annotations[].id` | note | unique id, same id shape as elements |
| `annotations[].text` | note | required, non-empty |
| `annotations[].structure_id` | note | the atlas key, same shape rule as `content.structure_id`; refused otherwise |
| `annotations[].mesh` | note | the raw mesh name the note was made on, the fallback when the atlas cannot resolve the key |
| `annotations[].point` | note | the spot on the mesh, in the model's own coordinate system: exactly three numbers, each within ±1e6, rounded to 5 decimals; optional, because a note can be attached to a structure without a picked spot |

A note with only a mesh name is valid on purpose: it is what a model that the atlas does not cover produces, and
refusing it would mean a student cannot annotate a model until an admin imports an atlas for it.

A `point` is model space, not page space. That is the whole point of storing it: a page coordinate would break the
moment the element is moved or resized on the board, while a model-space point survives a camera change, a re-open
and a re-export of the same geometry. The schema checks only the shape (three finite numbers, sane magnitude) and
never the geometry: the backend does not open the GLB, so a point that no longer sits on any mesh is still a valid
note, and the editor is what shows the mesh as gone instead of dropping the annotation.
