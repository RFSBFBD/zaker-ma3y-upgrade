from __future__ import annotations
from app.core.config import get_settings
from app.core.settings_store import set_setting
from app.storage.backends import LocalBackend
from conftest import make_user
from test_library import login

P1, P2, PADM = "01290000001", "01290000002", "01290000003"


def _isolate(monkeypatch, tmp_path):
    """A private folder per test, and the local backend, so nothing touches a real bucket."""
    monkeypatch.setattr(get_settings(), "media_dir", str(tmp_path))
    monkeypatch.setenv("MSP_STORAGE_BACKEND", "local")
    return LocalBackend(tmp_path)


def test_upload_flow_keeps_bytes_and_a_student_can_delete_them(db, monkeypatch, tmp_path):
    be = _isolate(monkeypatch, tmp_path)
    make_user(db, phone=P1); make_user(db, phone=P2)
    c, h = login(P1)
    r = c.post("/api/files/upload-url", json={"filename": "محاضرة.pdf", "mime": "application/pdf", "size_bytes": 1234}, headers=h)
    assert r.status_code == 201, r.text
    slot = r.json()
    assert slot["upload"]["method"] == "PUT"
    body = b"x" * 1234
    assert c.put(slot["upload"]["url"], content=body, headers={**h, "Content-Type": "application/pdf"}).status_code == 200
    done = c.post(f"/api/files/{slot['id']}/complete", json={}, headers=h)
    assert done.status_code == 200 and done.json()["status"] == "stored" and done.json()["size_bytes"] == 1234
    listing = c.get("/api/files").json()
    assert len(listing["files"]) == 1 and listing["stored_bytes"] == 1234 and listing["used_bytes"] >= 1234
    # another student cannot read or delete it: an id from outside is a 404, not a 403
    o, oh = login(P2)
    assert o.get(f"/api/files/{slot['id']}").status_code == 404
    assert o.delete(f"/api/files/{slot['id']}", headers=oh).status_code == 404
    assert o.get("/api/files").json()["files"] == []
    # the owner deletes it: row gone from the list, bytes gone from the backend
    assert c.delete(f"/api/files/{slot['id']}", headers=h).status_code == 204
    assert c.get("/api/files").json()["files"] == []
    assert c.get(f"/api/files/{slot['id']}").status_code == 404
    assert be.stat(slot["upload"]["url"].rsplit("/", 1)[-1].replace("api/files/blob/", "")) is None


def test_bad_type_oversize_and_quota_are_refused_before_any_bytes_arrive(db, monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    make_user(db, phone=P1)
    c, h = login(P1)
    assert c.post("/api/files/upload-url", json={"filename": "setup.exe", "mime": "application/pdf", "size_bytes": 10}, headers=h).json()["detail"] == "file_type_not_allowed"
    assert c.post("/api/files/upload-url", json={"filename": "a.bin", "mime": "application/x-msdownload", "size_bytes": 10}, headers=h).json()["detail"] == "file_type_not_allowed"
    assert c.post("/api/files/upload-url", json={"filename": "big.pdf", "mime": "application/pdf", "size_bytes": 201 * 1024 * 1024}, headers=h).json()["detail"] == "file_too_large"
    assert c.post("/api/files/upload-url", json={"filename": "a.pdf", "mime": "application/pdf", "size_bytes": 0}, headers=h).status_code == 422
    from app.models import User
    u = db.query(User).filter(User.phone == P1).one()
    u.quota_bytes = 500
    db.commit()
    assert c.post("/api/files/upload-url", json={"filename": "a.pdf", "mime": "application/pdf", "size_bytes": 5000}, headers=h).json()["detail"] == "quota_exceeded"


def test_bytes_over_the_cap_are_cut_off_and_nothing_is_stored(db, monkeypatch, tmp_path):
    be = _isolate(monkeypatch, tmp_path)
    make_user(db, phone=P1)
    set_setting(db, "max_file_mb", "0.001")  # 1048 bytes
    db.commit()
    c, h = login(P1)
    slot = c.post("/api/files/upload-url", json={"filename": "a.pdf", "mime": "application/pdf", "size_bytes": 900}, headers=h).json()
    assert c.put(slot["upload"]["url"], content=b"y" * 2000, headers=h).status_code == 413
    assert be.stat(slot["upload"]["url"].rsplit("/blob/", 1)[-1]) is None


def test_a_slot_without_bytes_cannot_be_completed_and_is_not_fillable_by_others(db, monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    make_user(db, phone=P1); make_user(db, phone=P2)
    c, h = login(P1)
    slot = c.post("/api/files/upload-url", json={"filename": "a.pdf", "mime": "application/pdf", "size_bytes": 10}, headers=h).json()
    assert c.post(f"/api/files/{slot['id']}/complete", json={}, headers=h).json()["detail"] == "upload_missing"
    o, oh = login(P2)
    assert o.put(slot["upload"]["url"], content=b"z" * 10, headers=oh).status_code == 404
    assert c.get("/api/files").json()["files"][0]["status"] == "pending"


def test_writes_need_a_session_and_the_csrf_header(db, monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    make_user(db, phone=P1)
    from fastapi.testclient import TestClient
    from app.main import app
    assert TestClient(app).post("/api/files/upload-url", json={"filename": "a.pdf", "mime": "application/pdf", "size_bytes": 10}).status_code == 401
    c, h = login(P1)
    assert c.post("/api/files/upload-url", json={"filename": "a.pdf", "mime": "application/pdf", "size_bytes": 10}).status_code == 403


def test_admin_sees_totals_per_student_and_a_student_does_not(db, monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    make_user(db, phone=P1); make_user(db, phone=PADM, role="admin")
    c, h = login(P1)
    slot = c.post("/api/files/upload-url", json={"filename": "a.pdf", "mime": "application/pdf", "size_bytes": 300}, headers=h).json()
    c.put(slot["upload"]["url"], content=b"q" * 300, headers=h)
    c.post(f"/api/files/{slot['id']}/complete", json={}, headers=h)
    ac, ah = login(PADM)
    r = ac.get("/api/admin/storage").json()
    assert r["file_count"] == 1 and r["total_bytes"] == 300 and r["backend"] == "local"
    assert r["students"][0]["bytes"] == 300 and r["students"][0]["quota_bytes"] > 0
    assert c.get("/api/admin/storage").status_code == 403
