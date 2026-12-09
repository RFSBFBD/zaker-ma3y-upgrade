"""A locked account that adds a subject must hear that it is locked.

Both refusals come out of the same function: can_add_subject is False for a locked account as well as for a trial
account that already has its one subject, so the trial-limit message used to win and the student was told a true
thing about the trial and a false thing about their own account. The lock has to be reported first.
"""
from __future__ import annotations

from conftest import make_user
from test_library import login

LOCKED_TEXT = "مقفول"
TRIAL_TEXT = "مادة واحدة"


def add_subject(client, headers, name="تشريح"):
    return client.post("/api/subjects", json={"name": name}, headers=headers)


def message(response) -> str:
    body = response.json()
    return body if isinstance(body, str) else str(body.get("message") or body.get("detail") or body)


def test_locked_account_is_told_it_is_locked_not_the_trial_limit(db):
    user = make_user(db, phone="01033334444")
    user.status = "locked"
    db.commit()
    client, headers = login(user.phone)

    r = add_subject(client, headers)

    assert r.status_code == 422
    text = message(r)
    assert LOCKED_TEXT in text, text
    assert TRIAL_TEXT not in text, text


def test_trial_account_still_gets_the_trial_limit(db):
    """The other half of the same branch: inside the trial the limit message is the right one."""
    user = make_user(db, phone="01033335555")
    client, headers = login(user.phone)

    assert add_subject(client, headers, "تشريح").status_code == 201
    r = add_subject(client, headers, "فسيولوجيا")

    assert r.status_code == 422
    text = message(r)
    assert TRIAL_TEXT in text, text
    assert LOCKED_TEXT not in text, text
