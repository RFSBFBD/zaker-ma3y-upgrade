# Universal Anatomy Atlas — design

Status: **design only.** Nothing in this document is implemented. The repository today ships **seven single-organ GLB
models** in `backend/app/library_content/` (kidney, liver and five others), loaded as `DRAFT` and published by an admin
one at a time. That is a small 3D library, not an atlas, and this document does not call it one.

The purpose of this file is to fix the data model and the asset rules **before** any code is written, so the first
structure row is added to a schema that can hold the whole atlas rather than being rebuilt later.

## What exists today (verified)

| Thing | Where | What it is |
| --- | --- | --- |
| Seven organ models | `backend/app/library_content/models/FMA*.glb` | One mesh set per organ, compressed, recoloured, preview PNG each |
| Manifest | `backend/app/library_content/manifest.json` | `key`, preview, model, faculties, subjects, topic, Arabic and English title, `source_url`, `author`, `license`, `attribution` |
| Provenance | same file | BodyParts3D (DBCLS), CC-BY-SA-2.1-JP, with the required credit line |
| Loader | `backend/app/api/library.py` | `is_glb()` checks the magic, version and declared length; `MAX_MODEL = 1.5 MB`; open-licence allowlist; nothing visible until an admin publishes it |
| Viewer | `web/src/app/pages/model-viewer.ts` | One model at a time: orbit, pan, zoom, reset, fit, snapshot into a note, WebGL fallback |
| Annotations | `web/src/app/pages/note-canvas.ts` | **Canvas-level only**: a sticker or note card placed on the page. Nothing is anchored to a point on a model |

What is missing for an atlas: systems, regions, structures, hierarchy, structure relationships, stable structure ids,
mesh-to-structure mapping, labels, a search index, and model-anchored annotations. All of it.

## The data model

Six tables. Names are proposals; the relationships are the point.

### `atlas_systems`
One row per anatomical system: skeletal, muscular, nervous, cardiovascular, respiratory, digestive, urinary, endocrine,
lymphatic, integumentary, reproductive.

| Column | Type | Note |
| --- | --- | --- |
| `id` | int pk | |
| `code` | text unique | `skeletal`, `muscular`, ... stable, used by code, never shown |
| `name_ar`, `name_en` | text | |
| `sort_order` | int | display order |

### `atlas_structures`
One row per anatomical structure. **The stable identifier is `code`, not a mesh name.**

| Column | Type | Note |
| --- | --- | --- |
| `id` | int pk | |
| `code` | text unique | The atlas's own id. Never changes once published. This is what annotations and bookmarks reference |
| `fma_id` | text null | FMA id when the source provides one (BodyParts3D does) |
| `system_id` | fk `atlas_systems` | |
| `parent_id` | fk self, null | The hierarchy: region -> organ -> part -> sub-part |
| `kind` | text | `region`, `organ`, `part`, `vessel`, `nerve`, `bone`, `muscle`, `other` |
| `name_ar`, `name_en`, `latin` | text | |
| `laterality` | text null | `left`, `right`, `bilateral`, `median` |
| `review_state` | text | `draft`, `in_review`, `approved`, `retired`. Only `approved` is student-visible |
| `reviewed_by`, `reviewed_at` | | A named human, not a process |
| `source_id` | fk `atlas_sources` | Where the anatomical facts came from |

### `atlas_sources`
Provenance and licence, per source, separate from the model files.

| Column | Note |
| --- | --- |
| `id`, `name`, `url` | |
| `license` | Must be on the open-licence allowlist the library already enforces |
| `attribution` | The exact credit line the licence requires |
| `commercial_ok` | boolean. A licence that forbids commercial use is refused, as NC already is in `knowledge/licences.py` |
| `notes` | What was modified (the manifest already says "simplified, recoloured and compressed") |

### `atlas_models`
One row per GLB asset. A structure can appear in more than one model (a kidney in the urinary model and in the
full-body model), so this is many-to-many through the next table.

| Column | Note |
| --- | --- |
| `id`, `code` | |
| `file_key` | Where the bytes are, through the storage backend |
| `bytes`, `sha256` | |
| `coordinate_system` | **A version string.** Model-anchored annotations store this, so a re-export that moves the origin can be detected instead of silently misplacing every note |
| `mesh_count`, `vertex_count`, `material_count` | Recorded at import, not guessed at runtime |
| `source_id` | |
| `review_state` | Same rule as structures |

### `atlas_mesh_map`
The join that makes selection possible: which mesh in which model is which structure.

| Column | Note |
| --- | --- |
| `model_id` fk, `structure_id` fk | |
| `mesh_name` | As it appears inside the GLB |
| `mesh_index` | Fallback when names are not unique or are missing |
| `primary` | boolean: the mesh to highlight when the structure is selected |
| `transform` | jsonb, only if a mesh needs a local offset |

**This table is the reason the atlas is not just a folder of files.** A structure with no mesh map cannot be selected,
highlighted or annotated.

### `atlas_annotations`
Two different things, deliberately in one table with a `kind` discriminator, because they share author, content and
timestamps but nothing else:

| Column | `kind = canvas` | `kind = model` |
| --- | --- | --- |
| `atlas_id` / `model_id` | null | required |
| `structure_id` | null | required (the anchor is on a structure, not on a mesh alone) |
| `mesh_name` | null | the mesh the point was picked on |
| `anchor_local` | null | `[x, y, z]` in the **model's local space** |
| `anchor_normal` | null | `[x, y, z]` when the annotation belongs to a surface |
| `coordinate_system` | null | copied from `atlas_models.coordinate_system` at creation |
| `screen_hint` | the page position | null |
| `body`, `author_id`, `created_at`, `updated_at` | shared | shared |

**The rule that matters: a model-anchored annotation stores local-space coordinates and the coordinate-system version,
never screen coordinates.** Screen coordinates are a rendering detail; storing them is why annotations drift when the
camera moves or the model is re-exported. On render, the client projects the local point through the current camera, so
the note stays on the anatomical point while the student orbits, zooms or resizes.

### `atlas_labels` and the search index
`name_ar`, `name_en`, `latin`, `synonyms[]` on the structure row, with a Postgres full-text index over all of them plus
`code` and `fma_id`. Arabic needs an explicit configuration decision (the built-in Arabic stemmer is weak); a trigram
index (`pg_trgm`) on the names is the pragmatic fallback and is what this design recommends.

## The asset pipeline

Nothing reaches a student without passing every step, in this order:

1. **Format**: GLB only. Magic, version and declared length checked the way `library.py:is_glb()` already does.
2. **Size**: a per-model ceiling (today 1.5 MB). Raise it only with a measured reason.
3. **Geometry limits**: mesh count, vertex and index count, material and texture count. Reject rather than silently
   degrade.
4. **External resources**: a GLB must not reference a remote texture or buffer. If it does, reject it; do not fetch it
   (that would be SSRF through an asset).
5. **Metadata extraction**: mesh names and counts read from the file, written into `atlas_mesh_map` and `atlas_models`.
6. **Preview**: one PNG rendered at import, stored beside the model.
7. **Optimisation**: meshopt or Draco, and LOD only if a model is measurably too heavy on a phone.
8. **Provenance**: source, licence, attribution, and what was modified.
9. **Human review**: a named reviewer moves `review_state` to `approved`. An import can never approve itself.
10. **Publish**: only then is the model served to a student.

A structure with no approved source, or a source whose licence is not on the allowlist, cannot be approved. The
existing library rules already work this way for images and models; the atlas inherits them rather than inventing a
second policy.

## Viewer capabilities this unlocks

Of the brief's viewer list, these need the atlas and are therefore deferred to it: select structure, highlight, isolate,
hide/show, transparency, layers, labels, search, selection details. These were delivered without it (see
`docs/IMPLEMENTATION_STATUS.md`): orbit, pan, zoom, reset camera, fit model, responsive resizing, WebGL fallback, loading
and failure states, and safe disposal of every GPU resource.

## What blocks real progress

1. **Assets and their licence.** Which source, and whether its licence covers this use. BodyParts3D is CC-BY-SA-2.1-JP
   and is already in use for the seven organ models. A full-body atlas needs either a licensed source or a large
   reviewed contribution. **Blocked on a decision from محمد.**
2. **Human anatomical review.** Every label in Arabic needs a reviewer who is qualified to approve it. The manifest
   already says the Arabic titles are unreviewed. **No reviewer has been named.**
3. **Effort.** The schema and the pipeline are a few days of work. Populating structures, mesh maps and reviewed labels
   for a full body is weeks, and is data work, not code.

Until 1 and 2 are answered, the honest scope is: the seven organs, selectable and annotatable at the level their meshes
allow, with no claim of a full-body atlas.
