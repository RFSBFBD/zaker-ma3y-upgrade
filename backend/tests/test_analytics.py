"""Page analytics: the public tracker stores anonymous page views, and only the admin can read the report."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import PageEvent
from conftest import make_user
from test_clarify import login


def _anon() -> TestClient:
    return TestClient(app)


def _view(visitor="v-aaaaaaaa1", **kw):
    body = {"visitor_id": visitor, "session_id": "s-" + visitor[-4:], "path": "/", "device": "mobile", "lang": "ar", "mode": "dark"}
    body.update(kw)
    return body


def test_track_stores_anonymous_page_views_and_events(db):
    c = _anon()
    r = c.post("/api/track", json={"events": [_view(), _view(kind="event", name="signup_done", path="/signup")]})
    assert r.status_code == 204
    rows = db.scalars(select(PageEvent).order_by(PageEvent.id)).all()
    assert len(rows) == 2
    assert rows[0].kind == "pageview" and rows[0].path == "/" and rows[0].user_id is None
    assert rows[1].kind == "event" and rows[1].name == "signup_done"
    assert rows[0].device == "mobile" and rows[0].lang == "ar" and rows[0].mode == "dark"


def test_track_never_fails_the_page(db):
    """An empty batch, an unknown kind and a name on a page view all answer 204: analytics is never an error surface."""
    c = _anon()
    assert c.post("/api/track", json={"events": []}).status_code == 204
    assert c.post("/api/track", json={"events": [_view(kind="banana", name="x")]}).status_code == 204
    row = db.scalars(select(PageEvent)).one()
    assert row.kind == "pageview" and row.name == ""      # the name is dropped when the kind is not an event


def test_track_is_rate_limited_per_ip_and_still_answers_204(db):
    """One address cannot flood the table: the burst cap holds, and the page still gets its 204."""
    c = _anon()
    for _ in range(65):
        assert c.post("/api/track", json={"events": [_view()]}).status_code == 204
    rows = db.scalars(select(PageEvent)).all()
    assert len(rows) == 60            # the first 60 of the minute were stored, the rest were dropped silently


def test_signed_in_tracking_links_the_account(db):
    u = make_user(db, phone="01012390001")
    c, h = login("01012390001")
    assert c.post("/api/track", json={"events": [_view()]}, headers=h).status_code == 204
    row = db.scalars(select(PageEvent)).one()
    assert row.user_id == u.id


def test_analytics_is_admin_only_and_reports_the_funnel(db):
    student = make_user(db, phone="01012390002")
    make_user(db, phone="01012390003", role="admin")
    anon = _anon()
    anon.post("/api/track", json={"events": [
        _view(visitor="v-aaaaaaaa1"),                                  # landing
        _view(visitor="v-aaaaaaaa1", path="/signup"),                  # account page
        _view(visitor="v-aaaaaaaa1", kind="event", name="signup_done", path="/signup"),
        _view(visitor="v-bbbbbbbb2"),                                  # a second visitor who only saw the landing
    ]})

    s, hs = login("01012390002")
    assert s.get("/api/admin/analytics", headers=hs).status_code == 403
    a, ha = login("01012390003")
    d = a.get("/api/admin/analytics?days=7", headers=ha)
    assert d.status_code == 200
    body = d.json()
    assert body["totals"]["visitors"] == 2
    steps = {x["id"]: x["visitors"] for x in body["funnel"]}
    assert steps["landing"] == 2 and steps["account"] == 1 and steps["signed_up"] == 1
    assert steps["home"] == 0 and steps["lecture"] == 0
    assert body["devices"][0] == {"key": "mobile", "count": 4}
    assert body["recent"] and body["recent"][0]["visitor"]
    assert student.id  # the student exists but sees nothing
