# Storage backends: where a file goes, and what happens when there is no room

One rule, applied to every write: **the first backend with room, in priority order, takes the file.** If no backend has
room the write is refused, and the refusal names every backend with the room it actually has. Nothing spills to a
backend that was not chosen for it, and nothing is dropped quietly.

## Configuration

`MSP_ASSET_STORES` is a JSON list, highest priority first. This is the planned shape; the `s3` row lands with the
S3 backend, and today only `local` and `fake` are accepted (an unknown kind is refused at start-up, not ignored):

```json
[
  {"name": "local",  "kind": "local", "priority": 1, "quota_bytes": 5000000000},
  {"name": "r2",     "kind": "s3",    "priority": 2, "quota_bytes": 10000000000,
   "endpoint": "https://<account>.r2.cloudflarestorage.com", "bucket": "zaker-media", "region": "auto"}
]
```

With no `MSP_ASSET_STORES` set there is one backend, `local`, on the media directory the app already owns
(`MSP_MEDIA_DIR`), and its limit comes from `MSP_ASSET_STORE_QUOTA_BYTES` (unset or `0` means no limit). `quota_bytes`
is a number this app enforces; it is not the disk's free space.

Kinds implemented today: `local` (atomic writes under one root) and `fake` (in memory, for tests). `s3` is next.

## What a row records

`assets.store` (migration `0043`, additive, server default `local`) is the backend that holds the bytes. A read goes to
that backend and nowhere else. If it is unreachable the API answers `503` with `{"code": "store_unavailable", "store":
...}` instead of serving a different file or an empty body.

## Not built yet

- The `s3` backend (SigV4 signing against R2/B2/Supabase, the limits of each free tier read from its own docs).
- `python -m app.storage_move --from <name> --to <name>`: copy, verify the checksum, update `assets.store`, delete.
- `GET /api/admin/storage`: per-backend objects, bytes, limit, free space, and the stores that are down.
- The admin alert at 85% of any store.
- Replicating **published library content only** to a second backend, with a reconcile report for anything else.
