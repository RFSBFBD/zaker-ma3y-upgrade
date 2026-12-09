# Storage architecture

What is stored where today, what survives a restart, and what has to change before any of it can be called durable.
Read `backend/app/lectures/storage.py` alongside this file; it is the whole storage layer (about 200 lines).

## The policy the code enforces

1. **Originals are not kept.** An upload exists on disk only while it is being converted. After conversion is verified
   the original is deleted and only metadata remains (`uploads.sha256`, size, mime, timestamps, status).
2. **Derived artifacts are the durable student data.** The extracted Markdown and the study pack live in PostgreSQL
   (`lectures.md`, `lectures.pack`), and `lectures.md_bytes + lectures.pack_bytes` counts against the quota. Note text,
   note images and exam references count too.
3. **A failed conversion keeps the original for a bounded time** (`failed_retention_hours`, default 24) so the student
   can retry, then the worker deletes it.
4. **Abandoned uploads are deleted after `abandoned_upload_hours`** (default 1).
5. **Temp space has its own ceiling** (`temp_quota_mb`, default 400) separate from the derived quota, so one huge
   in-flight file cannot block a student whose real usage is small.

## Where bytes actually live

| Kind | Location | Durable? |
| --- | --- | --- |
| Uploaded original, while converting | `MSP_MEDIA_DIR` (Render: `/data/media`) as `sha256[:16]-<upload id>.bin`, mode 0600 | **No** — ephemeral on Render |
| In-flight spool before it is adopted | same directory, `spool-*.part`, mode 0600 | **No** |
| Audio kept for transcription | `lectures.audio_path`, same directory | **No** |
| Extracted Markdown, study pack | PostgreSQL | Yes |
| Note text, exam references | PostgreSQL | Yes |
| Note images, library previews and 3D models | PostgreSQL (`note_images`, `library_items`) | Yes |
| Library models shipped with the app | `backend/app/library_content/` inside the image | Yes, but read-only: a new model needs a build |

The important consequence: **an ephemeral disk only loses uploads that are still being converted.** Nothing a student
expects to find later lives there. That is why the current Render deployment is survivable on a free instance with no
disk, and it is also why nothing new may be written there.

## What the code does well

- Never uses the student's filename. The path is the content hash plus the upload id, so a hostile name cannot traverse
  a path or overwrite another file.
- Spools in 1 MB pieces (`Spooled`), holding only the first 200 KB in memory for type sniffing and the running hash, so
  a 100 MB upload does not become 100 MB of RAM.
- Stops reading at `limit + 1` bytes, so an oversized body is refused without being fully received.
- Locks per user (`pg_advisory_xact_lock`) around quota reservation, so two concurrent uploads cannot both pass the
  check and then overshoot.
- Dedupes identical bytes per account: the same file twice is one upload and one charge.
- Purges: failed originals past retention, abandoned uploads, and orphan `*.bin` files that no row points at (older than
  10 minutes, so a file being written right now is never collected).

## What is missing

| ID | Gap |
| --- | --- |
| D-04 | **No storage abstraction.** Every operation calls `media_dir()` and then `os.open` / `os.replace` / `Path.glob`. Moving to S3-compatible or Neon Object Storage means editing business logic in several places, and there is no single place to add retries, signed URLs or a checksum check |
| D-03 | **No durability guarantee.** `MSP_MEDIA_DIR=/data/media` is an ephemeral Render disk. Audio and in-flight uploads vanish on a restart or redeploy. Acceptable only while the policy above holds |
| — | No upload retry from the client, no resumable upload, no checksum verification after a transfer |
| — | No signed-URL path, because nothing is ever served from storage: every byte goes through an authenticated API route |
| — | No lifecycle policy beyond the two purge windows above; no archive tier, no cost accounting per student beyond bytes |

## The change this needs (roadmap A3)

Introduce one interface and one implementation, then route the existing functions through it. The signatures the rest of
the app already calls stay the same, so nothing else has to move:

```
class Storage(Protocol):
    def put(self, key: str, data: bytes) -> str        # returns the stored path/key
    def open_stream(self, key: str) -> BinaryIO
    def delete(self, key: str) -> None                  # missing key is not an error
    def exists(self, key: str) -> bool
    def size(self, key: str) -> int
    def list(self, prefix: str) -> Iterable[str]
    def health(self) -> bool
```

`LocalStorage` implements it on `MSP_MEDIA_DIR` exactly as the code does today, so behaviour does not change and the
existing tests keep passing. An `S3Storage` implements the same interface for S3-compatible or Neon Object Storage and
is selected by configuration (`MSP_STORAGE=s3` plus endpoint, bucket, key and secret). Nothing is migrated by switching:
the original files are temporary by design, so a switch only affects new uploads. That is what makes this change safe.

Requirements the interface must keep once it is real: retries with backoff for a transient failure, a checksum check
after upload, keys that are still content hashes (never user names), per-student accounting untouched, and a health
check surfaced to the admin console so a broken bucket is visible before a student hits it.

## Testing this area

`tests/test_upload_streaming.py`, `tests/test_upload_title.py`, `tests/test_text_only_ingest.py`,
`tests/test_upload_limits.py`, `tests/test_lifecycle.py` (concurrent uploads vs temp quota),
`tests/test_duplicate_upload_stuck_lecture.py`, and the purge paths in `tests/test_storage*.py`.
All of them run against a real PostgreSQL and a real temp directory; none of them needs a network.
