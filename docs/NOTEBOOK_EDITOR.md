# Notebook editor (B2)

The drawing surface that sits on top of the versioned document from B1. It reads and writes the same
`nibras.notebook/v1` document through `/api/notebooks`, and it leaves `/api/notes` and its data alone.

- Route: `/notebook/:id` (Angular route `notebook/:id`, guarded by the same auth guard as the other pages)
- Component: `web/src/app/pages/notebook-editor.ts` + `.html` + `.css`
- Client: `Api.notebooks / notebook / createNotebook / saveNotebook / notebookVersions / notebookVersion / restoreNotebook / deleteNotebook`
- Screenshot harness: `web/tools/visual-check/serve-notebook.js` (mock API) + `shots-notebook.js` (drives the editor)

## What works

| Area | State |
| --- | --- |
| Canvas modes | board (infinite grid, zoom 12%–160%, pan) and page (A4, ruled, margin line). Switching mode saves a new revision. |
| Tools | select, pan, pen, highlighter, eraser, text, sticky, arrow, line, rectangle, ellipse. Colour (6 pens), width (1/2/3/5). |
| Freehand | points stored as fractions of the board with the pen pressure per point; the renderer splits the stroke into three pressure bands so the line thins and thickens. |
| Selection | click, shift-free multi-select by marquee, move (single and multi), resize from 8 handles, rotate from the top handle, layer front/back, lock, duplicate, delete. |
| Text | typed into the selected element from the properties panel; one operation per editing session, not per keystroke. |
| Undo / redo | operations, not snapshots: each change is stored as the elements it touched (`before` / `after`). A drag is one operation; a stroke is one operation; a text edit is one operation. History is capped at 200 steps, in memory. |
| Autosave | 900 ms debounce, `base_version` = the revision the editor holds, `request_id` per attempt, 3 retries with backoff, then a visible error. A `409` opens a conflict bar: keep mine (save on top of the newer revision) or open the server's copy. |
| Local safety net | the pending document is mirrored to `localStorage` per notebook; on reopen the editor offers to restore it. |
| Keyboard | V/H/P/M/E/T/S/A/L/R/O tools, Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y, Ctrl+S, Ctrl+D, Delete, Escape, Space to pan. |
| RTL | Arabic-first UI, `dir="rtl"` layout, mixed Arabic/Latin text renders in the correct run order. |

## What does not work yet (known, deliberate for B2)

- Image, sticker, 3D model, table, card, reference and lecture-excerpt elements: the schema accepts them and the
  editor draws a labelled placeholder, but there is no insert UI and no asset picker. The asset boundary (ids,
  versions, checksums, object storage) is still the next piece.
- Text is a single block: no wrapping inside the box, no rich text, no per-paragraph base direction, no font choice.
- Resize and rotate act on one element at a time; a multi-selection moves as a group only.
- The eraser removes whole strokes and elements, not part of a stroke.
- Undo history does not survive a reload, and it is per-tab (no shared history across devices).
- No collaboration, presence or merge: two tabs editing the same notebook end in a conflict, resolved by a person.
- Page mode is a single A4 page. Multi-page documents need a page model on top of this one.
- No image export, no print layout, no PDF.

## The locked-account switch

`backend/app/api/notebooks.py` has one constant and one function:

```python
WRITE_REQUIRES_ACCESS = os.getenv("MSP_NOTEBOOK_WRITE_REQUIRES_ACCESS", "0") in {"1", "true", "yes", "on"}

def _guard_write(db, user):
    if not WRITE_REQUIRES_ACCESS:
        return
    if get_access(db, user).state == "locked":
        raise HTTPException(403, {"code": "account_locked", ...})
```

Default off = today's behaviour (a locked account can still write its own notebook). Setting
`MSP_NOTEBOOK_WRITE_REQUIRES_ACCESS=1` refuses create / save / restore / delete from a locked account and leaves
reads open, the same rule `/api/student` already follows for AI work. Two tests cover both sides.

## Running the screenshot harness

```bash
cd web && npx ng build
cd web/tools/visual-check && node serve-notebook.js &
NODE_PATH=<dir with puppeteer-core> node shots-notebook.js
```

The script draws a pressure-varying stroke, a mouse stroke, a highlighter band, a rectangle, an arrow, a text note
and a sticky note, then checks undo/redo step by step, waits for the autosave, prints what the server received, and
screenshots board mode and page mode.

## Assets: upload, id, version, checksum

The document never carries bytes. An image element stores `asset_id` + `asset_version` and one `upload` ref;
the bytes live behind `backend/app/assets/store.py`.

- `POST /api/assets` (multipart, field `file`) sniffs the type from the bytes, not from the client: PNG, JPEG,
  WebP and glTF-binary only. Caps: 8 MB per image, 25 MB per model. It hashes the bytes and returns the asset
  already stored when the same student uploads the same bytes twice, so a retried upload cannot duplicate.
- `GET /api/assets` lists the student's assets for the picker; `GET /api/assets/{id}` serves the bytes with the
  checksum as `ETag` and an immutable cache header; `GET /api/assets/{id}/meta` returns the card;
  `DELETE /api/assets/{id}` soft-deletes.
- Every read is owner-scoped: another student gets 404, the same answer as a missing id.
- Saving a notebook checks every `upload` ref: the asset must be the student's and live (`asset_not_found`), and a
  pinned `asset_version` must be the version the server holds (`asset_version_stale`, 409). Library assets keep
  their own rule: one version today, so a pin the server cannot verify is still refused (`asset_version_unknown`).
- Quota: asset bytes count toward the student's derived storage, and the upload is refused with `quota_exceeded`
  when it would pass the cap.
- Storage is local disk under `MSP_MEDIA_DIR/assets`, sharded by the first two characters of the key, written
  through a temp file and `os.replace`. Swapping to an object store means implementing four methods
  (`put`, `read`, `exists`, `delete`) and returning that from `store()`; nothing in the document or the API changes.

In the editor: the image tool opens the picker (upload, or re-insert an existing asset). An upload places the
image straight away at its real aspect ratio; the properties panel shows the asset id and version.

Not done yet: no image transforms or thumbnails (the picker loads the original), no per-asset version bump (a new
version of the same asset is a new asset row), no object-store vendor, and no 3D-specific validation beyond the
glTF-binary sniff.

## The 3D element

A `model3d` element points at an uploaded glTF-binary asset (same boundary as images: id + version + checksum)
and carries the view with it:

- `content.camera` = `{position, target, zoom}`, written whenever the student stops turning the model. Turning the
  model is not an undoable edit, so the camera saves without pushing a history step.
- `content.structure` = the selected structure. There is no separate atlas table: the structure id is the model's
  own mesh name, listed by the viewer from the loaded file. That is the minimal anchor an annotation needs, and it
  costs no invented atlas.
- `content.hidden` = meshes the student hid; `content.meta.frozen` = the view is pinned, and the viewer stops
  responding to the pointer while still rendering the saved camera.
- The live viewport is a three.js canvas positioned over the element's box in screen pixels, imported only when a
  model is on screen. Only the selected model renders live; the others draw a card with the model id, the selected
  structure and the camera, so a board full of models does not open a dozen WebGL contexts.

Not done yet: no per-structure annotation list on the model (the structure id is stored and highlighted, but the
annotation UI belongs with the atlas work), no clipping planes or exploded views, no model version bump.
