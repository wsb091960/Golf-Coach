import fcntl
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from app.routers import r2_diagnostics as d

@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.setattr(d, 'ROOT', tmp_path)
    monkeypatch.setattr(d, 'enabled', lambda: True)
    return tmp_path

def request(owner=None, origin='https://golf-coach-pr31-r2-dev.onrender.com'):
    return SimpleNamespace(state=SimpleNamespace(golf_owner=owner), headers={'origin': origin})

def test_wrong_env(monkeypatch):
    monkeypatch.setattr(d, 'enabled', lambda: False)
    with pytest.raises(HTTPException) as e:
        d.authorize(request(d.owner_email()))
    assert e.value.status_code == 404

@pytest.mark.parametrize('owner', [None, 'not-owner@example.invalid'])
def test_owner_rejected(local, owner):
    with pytest.raises(HTTPException) as e:
        d.authorize(request(owner))
    assert e.value.status_code == 403

def test_cross_origin(local, monkeypatch):
    monkeypatch.setenv('GOLF_PUBLIC_URL', 'https://golf-coach-pr31-r2-dev.onrender.com')
    with patch.object(d, 'execute') as execute:
        with pytest.raises(HTTPException) as e:
            d.start(request(d.owner_email(), 'https://other.invalid'))
        assert e.value.status_code == 403
        execute.assert_not_called()

def test_owner_same_origin(local, monkeypatch):
    monkeypatch.setenv('GOLF_PUBLIC_URL', 'https://golf-coach-pr31-r2-dev.onrender.com')
    with patch.object(d, 'execute') as execute:
        response = d.start(request(d.owner_email()))
        assert response.status_code == 303
        assert response.headers['location'] == '/r2-diagnostics'
        execute.assert_called_once()

def test_success_and_persistence(local, monkeypatch):
    monkeypatch.setattr(d, 'run', lambda *a: {'passed': True, 'checks': [key for key, _ in d.CHECKS], 'object_key': 'private', 'secret': 'not for UI'})
    d.execute()
    report = d.read_report()
    assert report['status'] == 'passed' and len(report['checks']) == 6
    assert report['last_success'] == report['finished']
    assert 'secret' not in report and 'object_key' not in report
    with pytest.raises(HTTPException) as e:
        d.execute()
    assert e.value.status_code == 429

def test_failure_preserves_success(local, monkeypatch):
    d.save_report({'last_success': 'earlier', 'started_epoch': 0})
    monkeypatch.setattr(d, 'run', lambda *a: {'passed': False, 'checks': []})
    d.execute()
    assert d.read_report()['status'] == 'failed'
    assert d.read_report()['last_success'] == 'earlier'

def test_lock_rejects_overlap(local):
    with (local / 'r2-diagnostic.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(HTTPException) as e:
            d.execute()
        assert e.value.status_code == 409

def test_acceptance_not_repeated_after_manual_run(local, monkeypatch):
    with patch.object(d, 'run', return_value={'passed': True, 'checks': [key for key, _ in d.CHECKS]}) as runner:
        first = d.execute(acceptance_commit='test-commit')
        assert first['status'] == 'passed'
        assert d.execute(acceptance_commit='test-commit') == first
        runner.assert_called_once()
        first['started_epoch'] = 0
        d.save_report(first)
        d.execute()
        assert d.read_report()['acceptance_commit'] == 'test-commit'
        d.execute(acceptance_commit='test-commit')
        assert runner.call_count == 2
