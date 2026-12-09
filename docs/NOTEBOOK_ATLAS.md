# The atlas: domain model, the structure anchor, and the content we ship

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

Both directions are read-only for students. Creating atlas content is not an endpoint: the content is imported from
a licensed source by an operator, and a specialist reviews it before it is published.

## The content source: BodyParts3D 4.0

The atlas is filled from BodyParts3D 4.0, the part-of tree release of the Database Center for Life Science
(DBCLS), Japan.

- **Licence: CC BY 4.0.** Commercial use allowed, attribution required, no share-alike. The LSDB archive published
  a notice dated 26 November 2026 moving the download data to CC BY 4.0 and stating that the older `CC BY-SA 2.1
  Japan` header comment still present in some OBJ files is not the effective licence. The written record is in
  `NOTICE/bodyparts3d.md`.
- **Attribution line, shown in the product:** `BodyParts3D, Copyright 2008 DBCLS, CC BY 4.0`.
- Source download: `https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/partof_BP3D_4.0_obj_99.zip`

### What was imported

| | Count |
| --- | --- |
| Parts named by the source | 1,368 |
| Structures imported (the `human body` root is the organism, not a structure) | 1,367 |
| Systems / regions under the organism | 17 |
| Structures with a mesh of their own in this release | 822 |
| Mesh files mapped to a structure | 1,233 of 1,258 |

Names, FMA ids (`FMA7088`), and every parent/child edge come from the source files. Three subtrees were filed by
the source under a region rather than their system and were re-parented: the heart, the veins of the body, and the
left lung. Those three moves are the only editorial change to the tree and are listed here on purpose.

`tools/build_atlas.py` (generator, not shipped in the backend image) rebuilds the seed from the download;
`backend/app/atlas/import_bodyparts3d.py` writes the seed into the four tables.

### What the source does not have

Reported to the owner, not hidden: the release has no muscle bodies apart from the papillary muscles (9 named
parts), no peripheral nerves, no lymphatics, no teeth, no spleen, no uterus, ovaries or testes, no thyroid gland,
and no lung parenchyma (the lungs are airways and vessels only). Those are gaps for a second source or for the
owner's own drawings; they are not gaps in the atlas model.

### Arabic names

`name_ar` is a translation, not source data. 103 of the 1,367 structures carry a reviewed-by-us Arabic name; the
rest fall back to the English name so nothing renders blank, and each row carries `ar_pending: true` in the seed
so a reviewer can work through them.

## What is designed but not built

The directive lists more entities than an annotation needs: educational domain, 3D scene, scene layer,
educational reference, annotation, specialist review, and asset licence records. Of those, the licence and
attribution already exist where they belong, on library items (`source_url`, `author`, `license`, `attribution`),
and a sticker copy carries the credit line with it. The rest are not tables yet, deliberately: a scene table with
no scenes is a guess about how models will be split, and an annotation table with no annotation UI is dead weight.
