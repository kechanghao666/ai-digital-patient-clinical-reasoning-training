import subprocess
from types import SimpleNamespace

from scripts.watch_training import check_northbound


def test_healthy_api_still_reports_northbound_limit_without_log_content(monkeypatch):
    message = b'Conversation history limit reached: maximum 5000 conversations per user'
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: SimpleNamespace(stdout=b'private ' + message * 3))
    row = {'ok': True, 'http': 200}
    check_northbound(row, 60)
    assert row['northbound'] == 'conversation_limit_seen' and not row['ok']
    assert row['observed_limit'] == 5000 and 'private' not in str(row)


def test_unavailable_logs_do_not_replace_existing_failure(monkeypatch):
    def denied(*args, **kwargs):
        raise subprocess.CalledProcessError(1, 'docker', output=b'private')
    monkeypatch.setattr(subprocess, 'run', denied)
    row = {'ok': False, 'action': 'check app'}
    check_northbound(row, 60)
    assert row == {'ok': False, 'action': 'check app', 'northbound': 'unknown'}
