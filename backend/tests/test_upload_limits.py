"""The upload ceiling has to agree with the edge that sits in front of the API.

Production serves /api through a Cloudflare Pages Function (web/functions/api/[[path]].js), and Cloudflare refuses a
proxied request body over 100 MB. A ceiling above that is not a bigger upload: it is an upload that fails at the edge
with a Cloudflare page instead of a clean application error, and the student never learns why. This test pins the
default to the edge limit so a future "let's allow more" change has to think about the proxy first.
"""
from __future__ import annotations

from app.core.config import DEFAULT_SETTINGS, EDGE_MAX_UPLOAD_MB


def test_the_default_upload_ceiling_never_exceeds_the_edge_limit():
    assert EDGE_MAX_UPLOAD_MB <= 100
    assert int(DEFAULT_SETTINGS["max_upload_mb"]) <= EDGE_MAX_UPLOAD_MB


def test_the_temp_quota_is_larger_than_a_single_upload():
    """A student must be able to have one full-size upload in flight: a temp quota below the upload ceiling would
    refuse a legal file with "temp_quota" before the size check even ran."""
    assert int(DEFAULT_SETTINGS["temp_quota_mb"]) > int(DEFAULT_SETTINGS["max_upload_mb"])
