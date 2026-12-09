# BodyParts3D — licence record

## What we use

BodyParts3D 4.0, the part-of tree release, published by the Database Center for Life
Science (DBCLS) / NBDC, Japan.

- Download page: https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html
- File used: `partof_BP3D_4.0_obj_99.zip` (62 MB, 1,258 OBJ files)
- Licence page: https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html

## Licence in force: CC BY 4.0

Attribution required, commercial use allowed, no share-alike:

> BodyParts3D, Copyright 2008 DBCLS, CC BY 4.0

## Why this is the right licence, checked on 9 December 2026

The LSDB archive published a notice dated 26 November 2026 stating that the BodyParts3D
download data were moved to CC BY 4.0 (Creative Commons Attribution 4.0 International),
and that some OBJ files still carry an older header comment naming CC BY-SA 2.1 Japan.
The notice says the effective licence is CC BY 4.0 and that the files will be corrected
later.

Notice page: https://dbarchive.biosciencedbc.jp/update_histories/180

Practical consequence: the old per-file header comment is stale, not authoritative. If
anyone asks later, the notice above is the written evidence, and the licence page above
is the current licence text. Anything we ship that still says CC-BY-SA-2.1-JP must be
corrected to CC-BY-4.0.

## What we changed

Geometry was simplified (quadric decimation), recoloured, and packed into `.glb`. The
structure names, the FMA identifiers and the parent/child relationships are the source's
own data and were not edited. Simplified and recoloured derivatives are allowed under
CC BY 4.0 with the same attribution.

## What is not covered by this licence record

Nothing else. No other anatomical source is shipped in the atlas assets.
