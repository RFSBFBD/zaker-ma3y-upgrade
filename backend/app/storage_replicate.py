"""Copy published library content to a second backend, and say what the copy does and does not cover.

    python -m app.storage_replicate --to cold
    python -m app.storage_replicate --to cold --dry-run

Copies, never moves: the rows keep their store, so reads do not change. Only published library content is copied (a
published library item's model, a mapped atlas model); a student's own uploads are counted and left alone, on purpose.
"""
from __future__ import annotations

import argparse

from .assets import registry
from .core import db as dbm


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", dest="target", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dbm.init_engine()
    db = dbm.new_session()
    out = registry.replicate(db, to=args.target, dry_run=args.dry_run)
    verb = "would copy" if args.dry_run else "copied"
    print(f"[storage] {verb} {len(out['copied'])}, already there {len(out['already'])}, "
          f"failed {len(out['failed'])}, not replicated by design {out['not_replicated']}")
    if out["failed"]:
        print(f"[storage] failed assets: {out['failed']}")
    if out["missing_after"]:
        print(f"[storage] still missing on {args.target}: {out['missing_after']}")


if __name__ == "__main__":
    main()
