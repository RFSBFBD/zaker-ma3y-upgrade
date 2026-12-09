from __future__ import annotations

from app.core.settings_store import set_setting
from conftest import make_user
from test_library import login

CF = {'name': 'cf-free', 'kind': 'cloudflare', 'account_id': 'acc1', 'api_key': 'tok-AAAA1111', 'model': '@cf/x'}
GEM = {'name': 'gem-paid', 'kind': 'gemini', 'api_key': 'sk-BBBB2222', 'model': 'gemini-x', 'daily_usd': 1.0}
CHEAP = ('summary', 'quiz', 'flashcards', 'concept_map')
ACCURATE = ('qa', 'explain', 'video', 'admin')


def _scope(db, value):
    """Which tier may do what is the admin's separate decision (`ai_free_scope`, default "all" since the owner said the
    free model does everything). The tier split itself is the preset's own logic, so these tests set the scope."""
    set_setting(db, 'ai_free_scope', value)
    db.commit()


def _admin(db, monkeypatch):
    monkeypatch.setenv('MSP_SECRET_KEY', 'master-secret-for-tests-1')
    make_user(db, phone='01270000001', role='admin')
    return login('01270000001')


def test_the_preset_puts_every_task_on_the_free_key_and_respects_hand_set_routes(db, monkeypatch):
    """The owner's decision (2026-12-09): «الموديل خليه يعمل كل حاجة». With the default scope every task leads with the
    free key, the paid key stays behind it, and a route the admin pinned by hand survives a later provider change."""
    _scope(db, 'all')
    ac, ah = _admin(db, monkeypatch)
    free = ac.post('/api/admin/ai/providers', json=CF, headers=ah).json()['id']
    paid = ac.post('/api/admin/ai/providers', json=GEM, headers=ah).json()['id']

    view = ac.get('/api/admin/ai/preset').json()
    assert view['auto'] is True
    assert {t: view['recommended'][t]['provider_id'] for t in CHEAP + ACCURATE} == {t: free for t in CHEAP + ACCURATE}
    assert view['recommended']['summary']['tier'] == 1

    applied = ac.post('/api/admin/ai/preset', headers=ah).json()
    routes = {t: applied['current'][t]['provider_id'] for t in CHEAP + ACCURATE}
    assert routes['summary'] == free and routes['qa'] == free

    # the admin pins one route by hand: a later provider change must not silently undo it
    assert ac.put('/api/admin/ai/routes/summary', json={'provider_id': paid, 'model': ''}, headers=ah).status_code == 200
    ac.post('/api/admin/ai/providers', json={**CF, 'name': 'cf-free-2', 'api_key': 'tok-CCCC3333'}, headers=ah)
    assert ac.get('/api/admin/ai/providers').json()['routes']['summary']['provider_id'] == paid


def test_a_second_provider_does_not_move_work_off_the_free_key(db, monkeypatch):
    _scope(db, 'all')
    ac, ah = _admin(db, monkeypatch)
    only = ac.post('/api/admin/ai/providers', json=CF, headers=ah).json()['id']
    assert ac.get('/api/admin/ai/providers').json()['routes']['qa']['provider_id'] is None
    ac.post('/api/admin/ai/providers', json=GEM, headers=ah)
    routes = ac.get('/api/admin/ai/providers').json()['routes']
    assert routes['summary']['provider_id'] == only and routes['qa']['provider_id'] == only


def test_self_hosted_provider_needs_no_key_and_may_sit_on_a_private_address(db, monkeypatch):
    ac, ah = _admin(db, monkeypatch)
    local = {'name': 'local-vllm', 'kind': 'self_hosted', 'base_url': 'http://127.0.0.1:8000/v1', 'model': 'qwen-med'}
    r = ac.post('/api/admin/ai/providers', json=local, headers=ah)
    assert r.status_code == 201 and r.json()['kind'] == 'self_hosted'
    bad = {**local, 'name': 'pub', 'kind': 'openai_compat', 'daily_usd': 1.0}
    assert ac.post('/api/admin/ai/providers', json=bad, headers=ah).json()['detail'] == 'base_url_must_be_https'
    view = ac.get('/api/admin/ai/preset').json()
    assert view['recommended']['summary']['provider_id'] == r.json()['id']
    assert view['recommended']['summary']['tier'] == 1


def test_the_preview_and_the_button_agree_and_the_owners_default_uses_the_free_key(db, monkeypatch):
    """The owner's decision (2026-12-09): «الموديل خليه يعمل كل حاجة». With the default scope the free key leads every
    task, and what the preview shows must be exactly what pressing the button applies."""
    _scope(db, 'all')
    ac, ah = _admin(db, monkeypatch)
    free = ac.post('/api/admin/ai/providers', json=CF, headers=ah).json()['id']
    ac.post('/api/admin/ai/providers', json=GEM, headers=ah)
    view = ac.get('/api/admin/ai/preset').json()
    assert {t: view['recommended'][t]['provider_id'] for t in CHEAP + ACCURATE} == {t: free for t in CHEAP + ACCURATE}
    applied = ac.post('/api/admin/ai/preset', headers=ah).json()
    assert {t: applied['current'][t]['provider_id'] for t in CHEAP + ACCURATE} == \
           {t: view['recommended'][t]['provider_id'] for t in CHEAP + ACCURATE}, "preview and apply must agree"
