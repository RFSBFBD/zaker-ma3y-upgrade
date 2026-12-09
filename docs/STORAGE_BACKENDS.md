# Storage backends: where a file goes, and what happens when there is no room

One rule, applied to every write: **the first backend with room, in priority order, takes the file.** If no backend has
room the write is refused, and the refusal names every backend with the room it actually has. Nothing spills to a
backend that was not chosen for it, and nothing is dropped quietly.

## Configuration

`MSP_ASSET_STORES` is a JSON list, highest priority first. Kinds: `local`, `fake` (in memory, tests) and `s3`. An
unknown kind is refused at start-up, not ignored. S3 credentials are never in this list: they come from
`MSP_S3_ACCESS_KEY` and `MSP_S3_SECRET_KEY`, so the list itself can be logged.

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

The `s3` backend signs its own requests (SigV4, no SDK) and is exercised against a fake HTTP server in
`tests/test_s3_store.py`: PUT and GET round-trip, a 404 is a missing file, a 5xx is `StoreUnavailable`.

## What a row records

`assets.store` (migration `0043`, additive, server default `local`) is the backend that holds the bytes. A read goes to
that backend and nowhere else. If it is unreachable the API answers `503` with `{"code": "store_unavailable", "store":
...}` instead of serving a different file or an empty body.

## Moving and watching

- `python -m app.storage_move --from local --to r2 [--limit N] [--dry-run]` moves assets one by one: write to the
  target, verify the checksum against the row, update `assets.store`, commit, then delete the old copy. A crash leaves a
  duplicate, never a missing file. A target without room refuses and says how much it has.
- `GET /api/admin/storage` (admin only, read-only) returns, per backend: objects, bytes, limit, free space, whether it
  answers, and `used_pct`; plus `alerts`, every backend at or above 85% of its limit.

## Free tiers, read from each provider on 9 December 2026

| Provider | Free storage | Requests | Egress |
| --- | --- | --- | --- |
| Cloudflare R2 (developers.cloudflare.com/r2/pricing) | 10 GB-month | 1M Class A + 10M Class B / month | free (Standard class only) |
| Backblaze B2 (backblaze.com/cloud-storage/pricing) | first 10 GB | Class A/B/C free on pay-as-you-go | free up to 3x average stored |
| Supabase Storage (supabase.com/pricing) | 1 GB file storage on Free | unlimited API requests | 5 GB, and Free projects pause after a week idle |

## The second copy

`python -m app.storage_replicate --to cold [--dry-run]` copies **published library content only**: the model behind a
published library item, and every atlas model that carries a mapping. It copies, never moves, so the rows keep their
store and reads do not change. Its report is: copied, already there, failed (checksum), and how many assets exist that
this rule deliberately does not replicate - a student's own uploads. A second run finds everything already there.

## Not built yet

- Showing the storage report and its alerts in the admin console (the API exists, the screen does not).
