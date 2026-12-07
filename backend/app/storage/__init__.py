"""Storage layer for the files students upload (and later: Drive imports).

One interface, swappable backends: Cloudflare R2 in production (no egress fees, same account as
Workers AI), a local folder for development and tests. Nothing else in the app talks to a bucket
directly, so adding a second backend later is a config change, not a rewrite.
"""
from .backends import get_backend, StorageBackend, StorageError

__all__ = ["get_backend", "StorageBackend", "StorageError"]
