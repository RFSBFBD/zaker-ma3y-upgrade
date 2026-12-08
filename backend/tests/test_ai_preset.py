from __future__ import annotations

from conftest import make_user
from test_library import login

CF = {'name': 'cf-free', 'kind': 'cloudflare', 'account_id': 'acc1', 'api_key': 'tok-AAAA1111', 'model': '@cf/x'}
GEM = {'name': 'gem-paid', 'kind': 'gemini', 'api_key': 'sk-BBBB2222', 'model': 'gemini-x'}
CHEAP = ('summary', 'quiz', 'flashcards', 'concept_map')
ACCURATE = ('qa', 'explain', 'video', 'admin')


def _admin(db, monkeypatch):
    monkeypatch.setenv('MSP_SECRET_KEY', 'master-secret-for-tests-1')
    make_user(db, phone='01270000001', role='admin')
    return login('01270000001')


def test_preset_splits_cheap_work_from_accuracy_work_and_respects_hand_set_routes(db, monkeypatch):
    ac, ah = _admin(db, monkeypatch)
    free = ac.post('/api/admin/ai/providers', json=CF, headers=ah).json()['id']
    paid = ac.post('/api/admin/ai/providers', json=GEM, headers=ah).json()['id']

    view = ac.get('/api/admin/ai/preset').json()
    assert view['auto'] is True
    assert {t: view['recommended'][t]['provider_id'] for t in CHEAP} == {t: free for t in CHEAP}
    assert {t: view['recommended'][t]['provider_id'] for t in ACCURATE} == {t: paid for t in ACCURATE}
    assert view['recommended']['summary']['tier'] == 1 and view['recommended']['qa']['tier'] == 2

    applied = ac.post('/api/admin/ai/preset', headers=ah).json()
    routes = {t: applied['current'][t]['provider_id'] for t in CHEAP + ACCURATE}
    assert routes['summary'] == free and routes['qa'] == paid

    # the admin pins one route by hand: a later provider change must not silently undo it
    assert ac.put('/api/admin/ai/routes/summary', json={'provider_id': paid, 'model': ''}, headers=ah).status_code == 200
    ac.post('/api/admin/ai/providers', json={**CF, 'name': 'cf-free-2', 'api_key': 'tok-CCCC3333'}, headers=ah)
    assert ac.get('/api/admin/ai/providers').json()['routes']['summary']['provider_id'] == paid


def test_a_second_provider_turns_the_split_on_by_itself(db, monkeypatch):
    ac, ah = _admin(db, monkeypatch)
    only = ac.post('/api/admin/ai/providers', json=CF, headers=ah).json()['id']
    # one tier only: the preset leaves the routing alone, so the admin's own ordering still decides
    assert ac.get('/api/admin/ai/providers').json()['routes']['qa']['provider_id'] is None
    paid = ac.post('/api/admin/ai/providers', json=GEM, headers=ah).json()['id']
    routes = ac.get('/api/admin/ai/providers').json()['routes']
    assert routes['summary']['provider_id'] == only and routes['qa']['provider_id'] == paid


def test_self_hosted_provider_needs_no_key_and_may_sit_on_a_private_address(db, monkeypatch):
    ac, ah = _admin(db, monkeypatch)
    local = {'name': 'local-vllm', 'kind': 'self_hosted', 'base_url': 'http://127.0.0.1:8000/v1', 'model': 'qwen-med'}
    r = ac.post('/api/admin/ai/providers', json=local, headers=ah)
    assert r.status_code == 201 and r.json()['kind'] == 'self_hosted'
    bad = {**local, 'name': 'pub', 'kind': 'openai_compat'}
    assert ac.post('/api/admin/ai/providers', json=bad, headers=ah).json()['detail'] == 'base_url_must_be_https'
    view = ac.get('/api/admin/ai/preset').json()
    assert view['recommended']['summary']['provider_id'] == r.json()['id']
    assert view['recommended']['summary']['tier'] == 1
