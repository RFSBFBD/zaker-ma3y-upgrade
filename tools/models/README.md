# Model pipeline (offline, run by hand)
Binary STL (BodyParts3D, CC BY-SA 2.1 Japan, credit "BodyParts3D, Copyright 2008 Life Science Integrated Database Center licensed by CC Display-Inheritance 2.1 Japan") -> weld -> simplify -> centre and scale to a unit box -> meshopt-compressed GLB.
`npm i && node stl2glb.mjs in.stl out.glb 0.2 FMA7204`  (ratio = share of triangles kept; real size in mm is kept in mesh extras.sizeMM)
Measured 2026-11-26 (kept 20% of triangles): right kidney 19 KB, right femur 19 KB, molar 17 KB, liver 29 KB, lung lobe 43 KB, mandible 30 KB, heart wall 478 KB (5%: about 120 KB). Source STL: 0.5 to 16 MB each.
Derived GLBs stay CC BY-SA: each library item must carry its credit and licence link.
