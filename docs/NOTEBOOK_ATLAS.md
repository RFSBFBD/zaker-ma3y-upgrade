# The atlas: domain model and the structure anchor

A 3D file is not an atlas. The file is one asset; the atlas is the set of names, systems and relationships a
student can point at, and it has to outlive any particular model.

## What is built

Four tables in `backend/app/models.py`, created by migration `0041_atlas` (additive; the downgrade drops them and
loses no notebook data):

| Table | What it holds |
| --- | --- |
| `atlas_organisms` | a living thing, with `domain` (human, animal, plant, micro) and `variant_of_id` for variants (male body, female body, a subspecies) so a variant never duplicates the systems it shares |
| `atlas_systems` | a system of one organism; a faculty is not a system, the faculty decides who sees an atlas and the system is what the atlas contains |
| `atlas_structures` | a structure, nested through `parent_id` (heart > ventricle > wall) |
| `atlas_mesh_map` | which mesh names inside one asset represent one structure: many meshes per structure, and one mesh may serve several |

`backend/app/atlas/service.py` owns the writes (`upsert_organism`, `upsert_system`, `upsert_structure`,
`map_mesh`) and the reads the editor needs (`tree`, `anchor`, `organisms`).

## The stable id

A structure's identity is its `key`: a lowercase slug with dots for nesting, `heart.left_ventricle`. Not the row
id, and not a mesh name.

A mesh name belongs to one model file. Upload a better model and every mesh name can change; the mapping rows
change with it, and every annotation that stores `heart.left_ventricle` keeps working. That is the whole reason
the atlas exists before students have notes: retrofitting it later means migrating their annotations.

## The anchor on a 3D element

A model element stores two things:

- `content.structure` the raw mesh name the model itself reported. Always written when a mesh is picked, and the
  fallback for any model that is not in the atlas.
- `content.structure_id` the atlas key, when the atlas maps that mesh in that asset. Written after
  `GET /api/atlas/lookup?asset_id=&mesh=` resolves it.

Rendering resolves in the other direction: `GET /api/atlas/anchor?structure=&asset_id=` returns the mesh names that
represent a structure in this asset. An empty mesh list is a real answer (the structure exists, this model does not
show it), and the editor then keeps the raw mesh name.

Both directions are read-only for students. Creating atlas content lives behind `admin_user` in
`app/api/atlas_admin.py`, because real anatomical content needs a licence, an attribution and a specialist review
before a student sees it:

- `POST /api/admin/atlas/import` takes an organism, its systems and the nested structure tree, upserts by key, and
  refuses a bad key with a code instead of repairing it. Running the same file twice changes nothing.
- `POST /api/admin/atlas/map` ties mesh names to structure keys. When the model's bytes are here it reads the GLB's
  own JSON chunk and returns a mesh name the file does not report as `unknown` instead of storing it, so a mapping
  cannot drift away from the file it describes.
- `GET /api/admin/atlas/coverage` reports, per organism, its systems, structures and mapped assets, and per published
  model whether it is mapped at all. A gap is a number, not a surprise.
- `python -m app.atlas_import file.json` does the same from a shell, for a data drop that arrives as a file.

## A student's copy inherits the mapping

Mapping is written on an asset, and a student's model is a copy of the library's bytes. So when a model is copied
into a student's assets, the maps of any asset holding the same sha256 are copied with it (`copy_maps_by_sha`), and
an existing copy picks them up the next time it is used. One admin mapping therefore covers every student, before or
after it was written, without a second mapping table.

## One count, two places

The model card badge and the atlas browser both read `coverage_snapshot`: the same pass over the same tables. The
browser shows how many structures an organism has; a card shows how many of them that model actually carries. Those
are different numbers by nature, but they come from one query, so they cannot contradict each other, and a card says
so in words rather than showing a bare number.

## A model that is not mapped says so

The panel reads `GET /api/atlas/assets/{id}`. When nothing is mapped it says the model is not in the atlas and names
how many structures the file itself reports, so the list of mesh names underneath is explained rather than
contradicting the sentence above it. Nothing here invents anatomy: the fallback names are the ones inside the file.

## What is designed but not built

The directive lists more entities than an annotation needs tonight: educational domain, 3D scene, scene layer,
educational reference, annotation, specialist review, and asset licence records. Of those, the licence and
attribution already exist where they belong, on library items (`source_url`, `author`, `license`, `attribution`),
and a sticker copy carries the credit line with it. The rest are not tables yet, deliberately: a scene table with
no scenes is a guess about how models will be split, and an annotation table with no annotation UI is dead weight.

No anatomical content is imported, and nothing here claims a complete body or system exists. That needs licensed,
reviewed assets first.
