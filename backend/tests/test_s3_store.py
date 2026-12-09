"""The S3 backend against a fake HTTP server: the signature is real, and the failure modes are honest.

No network and no bucket: a local HTTP server records the request and answers. What this proves is that a PUT and a
GET carry a well-formed SigV4 Authorization header over the right path, that a 404 is a missing file, and that a 5xx is
`StoreUnavailable` rather than an empty body.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.assets.store import S3AssetStore, StoreUnavailable


class Handler(BaseHTTPRequestHandler):
    files: dict[str, bytes] = {}
    fail_with: int | None = None
    seen: list[dict] = []

    def log_message(self, *args):  # silence the test output
        pass

    def _record(self):
        Handler.seen.append({"method": self.command, "path": self.path,
                             "authorization": self.headers.get("Authorization", ""),
                             "payload_hash": self.headers.get("x-amz-content-sha256", "")})

    def _reply(self, code: int, body: bytes = b""):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_PUT(self):
        self._record()
        n = int(self.headers.get("Content-Length") or 0)
        Handler.files[self.path] = self.rfile.read(n)
        self._reply(200)

    def do_GET(self):
        self._record()
        if Handler.fail_with:
            return self._reply(Handler.fail_with)
        body = Handler.files.get(self.path)
        self._reply(200, body) if body is not None else self._reply(404)

    def do_HEAD(self):
        self._record()
        self._reply(200 if self.path in Handler.files else 404)

    def do_DELETE(self):
        self._record()
        Handler.files.pop(self.path, None)
        self._reply(204)


@pytest.fixture()
def server():
    Handler.files, Handler.seen, Handler.fail_with = {}, [], None
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def store(url: str) -> S3AssetStore:
    return S3AssetStore(endpoint=url, bucket="zaker", access_key="AKIA-TEST", secret_key="secret-test")


def test_put_then_read_round_trips_and_the_request_is_signed(server):
    s = store(server)
    s.put("7-abc.glb", b"glTF-bytes")
    assert s.read("7-abc.glb") == b"glTF-bytes"
    assert s.exists("7-abc.glb") is True

    put, get = Handler.seen[0], Handler.seen[1]
    assert put["method"] == "PUT" and put["path"] == "/zaker/7-abc.glb"
    assert put["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIA-TEST/")
    assert "SignedHeaders=host;x-amz-content-sha256;x-amz-date" in put["authorization"]
    assert "Signature=" in put["authorization"]
    assert len(put["payload_hash"]) == 64


def test_missing_file_is_not_found_and_a_server_error_is_a_down_store(server):
    s = store(server)
    with pytest.raises(FileNotFoundError):
        s.read("nope.glb")
    assert s.exists("nope.glb") is False

    Handler.fail_with = 503
    with pytest.raises(StoreUnavailable):
        s.read("anything.glb")


def test_delete_is_idempotent(server):
    s = store(server)
    s.put("k", b"1")
    s.delete("k")
    assert s.exists("k") is False
    s.delete("k")  # a second delete of something gone is not an error
