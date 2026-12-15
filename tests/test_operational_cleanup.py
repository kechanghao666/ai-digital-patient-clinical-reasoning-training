import sqlite3
from contextlib import closing

import pytest

from app.accounts import AccountStore
from app.sensitive_access import SensitiveAccessAudit, purge_expired_logins


def test_expired_rows_are_atomic_with_audit_and_scoped(tmp_path):
    dbfile = tmp_path / 'one.db'
    other = tmp_path / 'other.db'
    for path in (dbfile, other):
        AccountStore(path)
        with closing(sqlite3.connect(path)) as db, db:
            db.executemany('INSERT INTO login_attempts VALUES (?,1,?)', [('expired', 1), ('active', 1e12)])
            db.execute('CREATE TABLE sensitive_access_audit(id INTEGER PRIMARY KEY,event_json TEXT NOT NULL)')
            db.execute("CREATE TRIGGER interrupt BEFORE INSERT ON sensitive_access_audit BEGIN SELECT RAISE(ABORT,'interrupt'); END")
    with pytest.raises(sqlite3.IntegrityError):
        purge_expired_logins(dbfile)
    with closing(sqlite3.connect(dbfile)) as db:
        assert db.execute('SELECT COUNT(*) FROM login_attempts').fetchone()[0] == 2
        db.execute('DROP TRIGGER interrupt')
    assert purge_expired_logins(dbfile) == {'sessions':0,'attempts':1}
    assert SensitiveAccessAudit(dbfile).recent()[0]['scope']['attempts'] == 1
    for path, expected in ((dbfile, [('active',)]), (other,[('active',),('expired',)])):
        with closing(sqlite3.connect(path)) as db:
            assert db.execute('SELECT bucket FROM login_attempts ORDER BY bucket').fetchall() == expected
    assert not SensitiveAccessAudit(other).recent()
