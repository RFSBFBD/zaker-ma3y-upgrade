# Old notes vs the notebook: what the old one did, and what to carry over

Decision behind this document: the notebook replaces the old notes workspace from day one. No user had started on the
old one, so there is no data to migrate and no comparison of data to make. What matters is **capability**: everything
the old notes page could do that the notebook cannot, so nothing a student needed disappears quietly.

Both surfaces are in the repo, so this is read off the code, not from memory: `app/api/notes.py`, `app/models.py`
(`Note`, `NoteImage`), `app/api/scene.py`, `web/src/app/pages/notebook.ts` (old) against
`app/api/notebooks.py`, `app/notebook/schema.py`, `web/src/app/pages/notebook-editor.ts` (new).

## What the notebook already does better

| Capability | Old notes | Notebook |
| --- | --- | --- |
| Pages | one sheet per note | a stack of A4 pages, order changeable, undoable |
| History | none: a save overwrote the note | operation-level undo/redo, versioned saves, restore any revision |
| Files | images pasted into the note | assets with id, version and checksum behind a storage boundary |
| 3D | a model could sit in the scene | model elements with a camera, a composition picker, an atlas anchor, notes pinned to a point on a mesh |
| Library | stickers from the shelf | stickers **and** prepared models, credit line on the card before placement |
| Export | none | PDF, one page per page, honest about the text being pixels |
| Concurrency | last save wins silently | a revision check: a stale save is refused with the server's copy |

## What the old notes had and the notebook does not (yet)

1. **AI review of a note.** `POST /api/notes/{id}/review` sends the note text through the budget gate and returns what
   is missing, what needs a second look, and review questions. The notebook has no equivalent. This is the biggest real
   loss: it is the one feature that made a note something other than paper.
2. **Named labels on an image.** `PUT /api/notes/{id}/images/{img}/labels` stores up to 20 boxes with a short text each
   (`pages/photo-labels.ts` draws them). The notebook can draw shapes and text over an image, but there is no label
   that belongs to the image and survives moving it. Real loss for anatomy and histology photos.
3. **Tags, and filtering by tag.** `Note.tags` plus `GET /api/notes/tags`. The notebook has `subject_id` and
   `lecture_id` on the card but no tags and no filter UI.
4. **A note that belongs to a lecture.** The old list is filtered by the lecture a note came from. The notebook card
   carries `lecture_id`, and nothing in the UI sets it yet, so a notebook cannot be opened from a lecture.
5. **The student's own sticker shelf** (`GET /api/my-stickers`): stickers the student made from their own drawings.
   Partly covered by uploading an image or a `.glb` into the notebook, but there is no shelf of one's own items.
6. **A shareable "review file"** (`GET /api/notes/review-file`): the old surface could hand a note to review as a
   file. Not ported; the AI review above is the part that matters.

Exams and lecture emphasis endpoints live in the same module but are lecture features, not note features; they are
untouched by this decision.

## Recommended order to close the gap

1. AI review for the notebook (reads the text elements and the structure notes, same budget gate and rate limit). It is
   the feature a student would miss by name.
2. Labels on an image element: a small list of `{x, y, w, h, text}` on the element's content, drawn like the note
   leader lines, and it travels with the image because it is stored on the element.
3. Tags on the notebook card, plus a tag filter on the notebook list.
4. Open a notebook from a lecture (`lecture_id` is already in the schema), and the student's own shelf last.

Nothing here is built yet; this document is the list to work from.

## How the old surface is switched off

`MSP_OLD_NOTES_UI` (default `0`) is read once in `app/api/notebooks.py` and published at `GET /api/features`. With the
switch off:

- the nav has one entry, «النوتبوك», which opens the notebook list (`/notebooks`);
- the old route `/ملاحظات-قديمة` redirects to that list, so no saved link lands on a dead page;
- the old per-lecture notes popup is not rendered on the lecture page.

The old page, its API and its data are untouched: flipping `MSP_OLD_NOTES_UI=1` brings the whole surface back without a
release. Nothing is deleted until someone has used the notebook and confirmed this list is empty.
