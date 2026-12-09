"""What a glTF-binary file actually contains, read without a 3D engine.

The atlas needs one fact from a model file: the mesh names it reports, because those are the names a mapping and an
annotation are written against. Reading them from the JSON chunk is a few lines and keeps the importer honest: a
mapping that names a mesh the file does not contain is refused instead of stored and never seen again.
"""
from __future__ import annotations

import json


def mesh_names(data: bytes) -> list[str]:
    """Every name the file gives a mesh or a node, in file order, de-duplicated.

    Node names are included because that is what a viewer usually shows and what the notebook stores when a student
    clicks a mesh; mesh names are included because a file that names its meshes and not its nodes is just as valid.
    """
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not_glb")
    total = int.from_bytes(data[8:12], "little")
    i = 12
    while i + 8 <= len(data) and (total == 0 or i < total):
        length = int.from_bytes(data[i:i + 4], "little")
        kind = data[i + 4:i + 8]
        chunk = data[i + 8:i + 8 + length]
        if kind[:4] == b"JSON":
            try:
                doc = json.loads(chunk.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("bad_json_chunk") from exc
            out: list[str] = []
            for section in ("meshes", "nodes"):
                for row in doc.get(section) or []:
                    name = str(row.get("name") or "").strip()
                    if name and name not in out:
                        out.append(name)
            return out
        i += 8 + length
    raise ValueError("no_json_chunk")
