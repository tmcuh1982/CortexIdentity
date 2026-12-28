import json
import sqlite3
from secrets import token_bytes

import pytest
from test_gateway import HOST
from test_web_pilot import add_backup, login, provision

from web.cortexidentity_web.pilot import Pilot
from web.cortexidentity_web.registry import Registry


@pytest.fixture
def store(tmp_path):
    for name in ("data", "anchor"):
        (tmp_path / name).mkdir(mode=0o700)
    return (
        tmp_path / "data" / "main.db",
        tmp_path / "anchor" / "head.db",
        token_bytes(32),
    )


def test_restart(store):
    path, witness, _ = store
    with Registry(*store, create=True) as db:
        p = Pilot(HOST, registry=db)
        phone, handle = provision(p)
        session = login(p, phone, handle)
        backup = add_backup(p, session, phone)
        ticket, options = p.login_options()
        with pytest.raises(PermissionError):
            Registry(*store)
    for file in (path, witness):
        assert file.stat().st_mode & 0o077 == 0
        data = file.read_bytes()
        for value in (
            b"alex",
            phone.identifier,
            session.encode(),
            ticket.encode(),
            handle.encode(),
        ):
            assert value not in data
    with Registry(*store) as db:
        p = Pilot(HOST, registry=db)
        with pytest.raises(PermissionError):
            p.session(session)
        with pytest.raises(PermissionError):
            p.login(ticket, phone.reply(options))
        with pytest.raises(PermissionError):
            p.bootstrap("alex")
        session = login(p, backup, handle)
        options = p.manage(session, "recover")
        p.manage(session, "recover", backup.reply(options, count=0))
    with Registry(*store) as db:
        p = Pilot(HOST, registry=db)
        assert login(p, backup, handle)
        with pytest.raises(PermissionError):
            login(p, phone, handle)


def test_counter(store):
    with Registry(*store, create=True) as db:
        p = Pilot(HOST, registry=db)
        phone, handle = provision(p)

        def attempt(p):
            ticket, options = p.login_options()
            proof = json.loads(phone.reply(options, count=3))
            proof["response"]["userHandle"] = handle
            return p.login(ticket, json.dumps(proof))

        assert attempt(p)
    with Registry(*store) as db, pytest.raises(PermissionError):
        attempt(Pilot(HOST, registry=db))


@pytest.mark.parametrize(
    "reason", ["key", "origin", "rollback", "corrupt", "missing", "mode"]
)
def test_restart_denied(store, reason):
    path, witness, key = store
    with Registry(*store, create=True) as db:
        p = Pilot(HOST, registry=db)
        phone, _ = provision(p)
    before = path.read_bytes()
    with Registry(*store) as db:
        Pilot(HOST, registry=db).remove("alex", phone.identifier)
    if reason == "rollback":
        path.write_bytes(before)
    if reason == "corrupt":
        with sqlite3.connect(path) as conn:
            conn.execute("UPDATE snapshots SET payload=randomblob(64)")
        conn.close()
    if reason == "missing":
        witness.unlink()
    if reason == "mode":
        path.chmod(0o644)
    with (
        pytest.raises(PermissionError),
        Registry(path, witness, token_bytes(32) if reason == "key" else key) as db,
    ):
        Pilot("other.test" if reason == "origin" else HOST, registry=db)


@pytest.mark.parametrize("staged", [True, False])
def test_interrupted_removal(store, monkeypatch, staged):
    with Registry(*store, create=True) as db:
        p = Pilot(HOST, registry=db)
        phone, handle = provision(p)
        token = login(p, phone, handle)

        def fail():
            raise OSError

        if staged:
            monkeypatch.setattr(db, "_promote", fail)
        else:
            db._data.execute("PRAGMA query_only=ON")
        with pytest.raises(PermissionError):
            p.remove("alex", phone.identifier)
        with pytest.raises(PermissionError):
            p.session(token)
    with Registry(*store) as db:
        if not staged:
            with pytest.raises(PermissionError):
                Pilot(HOST, registry=db)
        else:
            p = Pilot(HOST, registry=db)
            with pytest.raises(PermissionError):
                login(p, phone, handle)
