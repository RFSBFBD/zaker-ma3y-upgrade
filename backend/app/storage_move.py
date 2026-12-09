"""Move stored assets from one backend to another, one command, with the checksum checked on the way.

    python -m app.storage_move --from local --to r2 --limit 200
    python -m app.storage_move --from local --to r2 --dry-run

Every asset moves with its row: the bytes are written to the target, the checksum is verified against the row, the row
is updated and committed, and only then is the old copy deleted. A failure is reported per asset and the run stops at
the limit, so a partial move is a list of what moved and what did not.
"""
from __future__ import annotations

import argparse

from sqlalchemy import select

from .assets import registry
from .core import db as dbm
from .models import Asset


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="source", required=True)
    ap.add_argument("--to", dest="target", required=True)
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dbm.init_engine()
    db = dbm.new_session()
    rows = db.scalars(select(Asset).where(Asset.store == args.source, Asset.deleted_at.is_(None))
                      .order_by(Asset.id).limit(args.limit)).all()
    moved = failed = 0
    total = 0
    for asset in rows:
        try:
            out = registry.move(db, asset=asset, to=args.target, dry_run=args.dry_run)
        except (registry.QuotaExceeded, registry.StoreUnavailable, ValueError, LookupError) as exc:
            failed += 1
            print(f"[storage] asset {asset.id} stayed in {args.source}: {exc}")
            continue
        if out.get("moved"):
            moved += 1
            total += out["bytes"]
            print(f"[storage] asset {asset.id}: {out['from']} -> {out['to']} ({out['bytes']} bytes)")
        elif out.get("would_move_bytes"):
            moved += 1
            total += out["would_move_bytes"]
    print(f"[storage] {'would move' if args.dry_run else 'moved'} {moved}, failed {failed}, {total} bytes")
    print(registry.report(db)["stores"])


if __name__ == "__main__":
    main()
