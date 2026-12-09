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
- No page thumbnails. The page strip is a counter with buttons, so pages are reordered by slot, not by dragging a preview.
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

`shots-point-notes.js` drives the point notes on a live 3D element: it places a sticker, selects it, clicks the mesh,
types a note and adds it, then prints the leader-line count, the anchor dot and what the server received, reloads and
checks the line comes back, orbits the camera and checks the anchor moved while the line stayed, and finally patches
the note's mesh to one the model does not have and checks the panel flags it while the line still draws.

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

## Pages

Page mode is a stack of pages, and the document is written as schema version 2: one block per page, each with its
own element list (see `NOTEBOOK_DOCUMENT_SCHEMA.md`). A version 1 document still opens: it is read as a single
page, and it becomes version 2 the first time a page is added.

The strip in the top bar shows `صفحة N / M` with previous, next, add, duplicate, delete, and **قدّم / أخّر** to move
the current page one slot earlier or later. Delete is refused on the last page, and board mode is one page: switching
to board while more than one page exists is refused with a message instead of quietly dropping pages.

A page move is undoable through the same stack as an edit, and it touches nothing on the page: the same page stays
selected, and its elements keep their ids, their annotations and each 3D element's stored camera, because the page
block moves as a whole. The undo entry stores the two slots rather than element snapshots, so a move never re-writes
the elements it moved past. Page thumbnails are not built: a real preview needs a render of every page (3D canvases
and shaped Arabic included), which is a job of its own.

Two behaviours worth knowing:

- Elements belong to the page you are on. Switching pages writes the working buffer back into the page it came
  from and loads the next one, so a save only ever touches the pages it changed.
- Undo history is cleared when you switch pages. Undoing across a page boundary would have to restore elements
  into a page the student is not looking at, which reads as a ghost edit; a per-page history is the safer default
  and it is what a paper notebook does.

## PDF export

The `PDF` button in the top bar downloads the notebook as a PDF, one PDF page per notebook page, A4 (landscape if
the page is wider than it is tall).

**The raster path is the default, and it is the only path shipped tonight.** Each page is captured from the
browser at 2x, as a JPEG, and wrapped into a PDF by a hand-written writer (`web/src/app/pages/notebook-pdf.ts`)
with no new dependency: a catalog, a page tree, and one `/DCTDecode` image per page.

What that means for the student:

- What you see is what you get, Arabic shaping included, because the browser shaped it before capture.
- The text in the PDF is **pixels**: not selectable, not searchable, not copyable, and it does not sharpen when
  zoomed. Around 200 KB per page at 2x.
- Glyph shapes can differ slightly from the screen when a webfont is involved, because the capture uses the fonts
  available to the renderer.
- A 3D model exports as its static card, not a live view: a WebGL canvas cannot be serialised into the page image.

Switch: `MSP_NOTEBOOK_PDF_EXPORT` (`raster` by default, `off` hides the button). The editor reads it from
`GET /api/notebooks/export`, which also reports `selectable_text: false`, so the UI can tell the truth in the
button's tooltip instead of letting the student discover it after the download.

### The vector path is the known follow-up, and it needs a decision

Selectable, searchable text in the PDF is worth having. It is not a small change and it needs two things that are
the product owner's call, not something to slip in on a branch at night:

1. **A shaping pipeline.** Either a server-side Arabic shaper (contextual forms, ligatures, bidi, line breaking)
   writing text into the PDF, or a headless browser that embeds fonts. The browser already does this correctly;
   the server does not.
2. **A font licence.** Embedding a typeface in a PDF that a student downloads and keeps is a licence question.
   The screen font and a PDF-embeddable font are not necessarily the same licence. Until that is answered, do not
   embed one.

Until both are settled, raster stays the default. The switch exists so the vector path can be turned on per
environment the day it lands, without a second UI change.

Known issues in this area:

- Raster export of a page that holds a 3D model exports the static card. A printable still of the model needs the
  viewer to render one frame into a PNG asset on demand.
- The board's selection handles are stripped from the capture, but anything drawn in a live canvas over the board
  (the 3D viewport) is outside the SVG and therefore outside the picture.

## Sticker library

The sticker button in the tool rail opens the library: the published library items visible to the student's
faculty, grouped by the library's own subject tags, with the credit line on every tile.

- A sticker is not a new kind of content. Using one copies its bytes into the student's own assets, once per
  student and deduplicated by checksum, and the element stores `asset_id` + `asset_version` like every other
  element. The copy is deliberate: a notebook kept for a year must not go blank because an admin retired an item,
  and the credit line has to travel with the sticker.
- Drag a tile onto the page and it lands where you dropped it; click a tile and it lands in the middle of the view.
- A static sticker is the `sticker` element: the picture plus its credit line under it.
- An interactive 3D sticker is its own element type, `sticker3d`: a model asset, a camera and a pinned structure.
  It reuses the same asset boundary and the same viewer as `model3d`, and it draws the same static card when it is
  not selected, so a page of stickers does not open a dozen WebGL contexts.
- `POST /api/stickers/{library_id}/use` is the only write. An item that is not published and visible to the
  student's faculty does not exist as far as the editor is concerned.

Not done yet: no sticker search, no favourites, no student-made sticker packs (an upload is still the way to add
your own), and no thumbnail generation (tiles load the library preview).

## The atlas anchor

The 3D viewer stores the raw mesh name a model reported, and the atlas key beside it when the atlas maps that mesh
in that asset (`GET /api/atlas/lookup`). The card shows the key when there is one and the mesh name otherwise.
`docs/NOTEBOOK_ATLAS.md` covers the model, the stable key and what is deliberately not built yet.

## Annotations

Two kinds, both stored in the document, so both survive save and reload:

**A note on the page.** The pin button in the tool rail drops an `annotation` element: a note card pinned to a
region of the page, with its own text. It behaves like any other element (move, resize, delete, undo) and its text
is edited in the properties panel or by double-clicking it.

**A note on a structure.** With a 3D element selected, pick a structure in the panel (or from the atlas browser),
type the note and add it. Each note stores:

- `text`, the note itself;
- `structure_id`, the atlas key, when the atlas knows the structure;
- `mesh`, the raw mesh name the model reported;
- `point`, the spot on the mesh the note hangs off, in the model's own space, when the note was made by clicking the
  model.

The key is what reattaches the note when the model is replaced; the mesh name is what keeps the note readable on a
model the atlas does not cover. When a model is upgraded and the mapping changes, the note still resolves through
its key, and only a note with no key at all depends on the mesh name.

**A note pinned to a spot.** Clicking the mesh picks a point, so a note can point at the valve rather than at the
whole atrium. The click is raycast against the model's meshes and the hit is converted into the model's own
coordinate system before it is stored, so the stored point means the same physical spot at any camera angle and at
any size the element has on the board. Only a click picks: the picker gives up when the pointer moved more than 5px
or the button was held longer than 700ms, so turning the model never drops a note. The picked spot shows in the panel
(«النقطة المختارة» with the three numbers) with a clear button until the note is added.

A note that has a point draws a leader line: a dot on the spot itself and a line out to the note's text. The line is
re-projected from the model on every draw, so it follows the camera while the model is turned, and it follows the
element when it is dragged around the board. It is not stored as a page coordinate: on reopen the line comes back
from the stored point, whatever camera the element was left with.

**When the structure a point belonged to is gone.** A new version of a model can drop or rename a mesh, and the note
is not dropped with it. Its text, key and point all stay, and the line keeps drawing on the same spot, because the
point lives in the model's own coordinate system and re-exporting the same geometry does not change that. The panel
says the mesh is gone («المجسم مش في النسخة دي») instead of pretending the note is still attached to it. The key is
what can reattach the note: if the atlas maps the same structure to a different mesh in the new version, the note
already carries that key. If the model's own coordinate system itself changed (a re-export with a different origin or
scale), the stored point can no longer be trusted, and the honest fix is to delete the note and add it again on the
new mesh; nothing guesses a new spot. Notes made before points existed carry no `point`: they still list in the panel
with their key and mesh, they just draw no line.

## The atlas browser

The map button opens the atlas: organisms at the top, then every structure of the selected organism, nested, with
its key beside its name. Picking one applies it to the selected model: the key goes into `structure_id`, and the
first mesh the atlas maps for this asset goes into `structure`, so the viewer highlights it immediately.

If the atlas has no rows the panel says so plainly, and the composition list falls back to the mesh names the model
itself reports. That is the same fallback the document has, so nothing here is a dead end while the atlas is empty.

## The static card has buttons

A 3D element that is not selected draws a static card, and the card now carries two buttons: **see it live** and
**pick composition**. Without them a student had no way to discover that the card becomes interactive, which is a
discoverability bug, not a styling choice.

## The notebook and its lecture

`notebooks.lecture_id` existed in the schema from the first migration and nothing ever set it, so a notebook could not
be found from the lecture it was written for. `POST /api/notebooks/{id}/lecture` with `{"lecture_id": N}` attaches it
and `{"lecture_id": null}` detaches it; the lecture must be the student's own, and someone else's id is a 404
`lecture_not_found` rather than a silent attach. `GET /api/notebooks?lecture_id=N` is the same list endpoint filtered,
so the lecture page asks one question and gets one answer.
