import sqlite3
from contextlib import closing
from datetime import datetime
from uuid import UUID

import pytest

from cortexidentity import (
    Operation,
    PhoneAuthority,
    ProvisionedAuthority,
    RegistryStore,
    SimulatedPhone,
    StorageError,
)

KEYS = {"ref_a": "fake-secret-A", "ref_b": "fake-secret-B", "next": "fake-next"}


@pytest.fixture
def paths(tmp_path):
    return tmp_path / "main.db", tmp_path / "witness.db"


def service(store):
    return ProvisionedAuthority(store=store, simulated_keys=KEYS)


def setup_registry(store):
    auth = service(store)
    auth.provision_device("a", "PL", "salon", "ref_a")
    auth.provision_device("b", "BE", "bureau", "ref_b")
    auth.register_person("resident")
    return auth


def test_reboot_and_restore(paths, tmp_path):
    old = tmp_path / "old.db"
    latest = tmp_path / "latest.db"
    with RegistryStore(*paths, create=True) as store:
        auth = setup_registry(store)
        public = auth.start("a", key=KEYS["ref_a"])
        token = auth.verify("a", public, "resident")
        store.backup(old)
        auth.suspend_person("resident")
        auth.revoke_device("b")
        store.backup(latest)
        with pytest.raises(FileExistsError):
            store.backup(latest)
    with pytest.raises(StorageError):
        RegistryStore(old, paths[1])
    for path in (paths[0], latest):
        with RegistryStore(path, paths[1]) as store:
            auth = service(store)
            with pytest.raises(PermissionError):
                auth.resolve("a", token)
            with pytest.raises(PermissionError):
                auth.start("b", key=KEYS["ref_b"])
            with pytest.raises(PermissionError):
                auth.confirm_site("b", "BE", "bureau")
            new = auth.start("a", key=KEYS["ref_a"])
            assert not auth.resolve("a", new).authenticated
            with pytest.raises(PermissionError):
                auth.verify("a", new, "resident")


def test_persist_denied_mismatch_and_rotation(paths):
    with RegistryStore(*paths, create=True) as store:
        auth = setup_registry(store)
        token = auth.start("a", key=KEYS["ref_a"])
        auth.rotate_key("a", "next")
        with pytest.raises(PermissionError):
            auth.resolve("a", token)
        with pytest.raises(PermissionError):
            auth.start("b", "PL", key=KEYS["ref_b"])
        with pytest.raises(PermissionError):
            auth.rotate_key("a", "ref_b")
    with RegistryStore(*paths) as store:
        auth = service(store)
        assert auth.snapshot().devices[1].status == "suspended"
        with pytest.raises(PermissionError):
            auth.start("a", key=KEYS["ref_a"])
        with pytest.raises(PermissionError):
            auth.rotate_key("a", "ref_a")
        with pytest.raises(PermissionError):
            auth.provision_device("c", "PL", "salon", "ref_a")
        assert auth.start("a", key=KEYS["next"])


def test_no_session_or_phone_material_and_minimal_audit(paths):
    phone = SimulatedPhone("resident")
    with RegistryStore(*paths, create=True) as store:
        auth = PhoneAuthority(store=store, provider=phone, simulated_keys=KEYS)
        auth.register_person("resident")
        auth.provision_device("a", "PL", "salon", "ref_a")
        with pytest.raises(PermissionError):
            auth.start("private_marker", key="wrong-key")
        public = auth.start("a", key=KEYS["ref_a"])
        req = auth.begin_pairing("a", public, "resident")
        response = phone.approve(req)
        proof = auth.exchange("a", public, req.code, response)
        token = auth.finish_pairing("a", public, proof)
        op = Operation(
            action="read",
            resource="private_marker",
            recipient="resident",
            channel="phone",
        )
        request = auth.begin_confirmation("a", token, op)
        approval = auth.exchange("a", token, request.code, phone.approve(request))
    for path in paths:
        data = path.read_bytes()
        for value in [
            *KEYS.values(),
            public,
            req.code,
            response,
            proof,
            token,
            request.code,
            approval,
            "private_marker",
            "wrong-key",
        ]:
            assert value.encode() not in data
    with closing(sqlite3.connect(paths[0])) as db:
        rows = db.execute("SELECT * FROM audit").fetchall()
        assert {r[4] for r in rows} == {"allow", "deny"}
        assert "resident" not in repr(rows)
        for event, at, device, _, _, reason in rows:
            assert UUID(event).version == 4
            assert datetime.fromisoformat(at).utcoffset().total_seconds() == 0
            assert device in (None, "a")
            assert reason in ("ok", "rejected")
        with db:
            db.execute("UPDATE audit SET at_utc='2000-01-01'")
    with RegistryStore(*paths) as store:
        auth = PhoneAuthority(store=store, provider=phone, simulated_keys=KEYS)
        with pytest.raises(PermissionError):
            auth.consume_confirmation("a", token, approval, op)
        with pytest.raises(PermissionError):
            auth.resolve("a", token)
    with closing(sqlite3.connect(paths[0])) as db:
        assert not db.execute(
            "SELECT 1 FROM audit WHERE at_utc='2000-01-01'"
        ).fetchall()


def test_exclusive_store_and_no_fallback(paths):
    with pytest.raises(StorageError):
        RegistryStore(*paths)
    with RegistryStore(*paths, create=True) as store:
        auth = setup_registry(store)
        with pytest.raises(StorageError):
            service(store)
        with pytest.raises(StorageError):
            RegistryStore(*paths)
        with pytest.raises(ValueError):
            ProvisionedAuthority(
                simulated_keys=KEYS, snapshot=auth.snapshot(), store=store
            )
    with pytest.raises(FileExistsError):
        RegistryStore(*paths, create=True)
    with closing(sqlite3.connect(paths[0])) as db, db:
        db.execute("UPDATE registry SET payload='{}'")
    with pytest.raises(StorageError):
        RegistryStore(*paths)


def test_failure_between_commits_blocks_restart(paths, monkeypatch):
    with RegistryStore(*paths, create=True) as store:
        auth = setup_registry(store)
        token = auth.start("a", key=KEYS["ref_a"])
        save = store._save

        def fail(state):
            save(state)
            raise sqlite3.OperationalError

        monkeypatch.setattr(store, "_save", fail)
        with pytest.raises(StorageError):
            auth.revoke_device("a")
        with pytest.raises(StorageError):
            auth.resolve("a", token)
        with pytest.raises(StorageError):
            auth.start("b", key=KEYS["ref_b"])
    with pytest.raises(StorageError):
        RegistryStore(*paths)


def test_suspended_rotation_and_reinstallation(paths):
    with RegistryStore(*paths, create=True) as store:
        auth = setup_registry(store)
        auth.suspend_device("a")
        auth.rotate_key("a", "next")
        auth.revoke_device("b")
    with RegistryStore(*paths) as store:
        auth = ProvisionedAuthority(
            store=store, simulated_keys={"next": KEYS["next"], "fresh": "fake-new"}
        )
        with pytest.raises(PermissionError):
            auth.start("a", key=KEYS["next"])
        auth.confirm_site("a", "BE", "bureau")
        assert auth.resolve("a", auth.start("a", key=KEYS["next"])).site == "BE"
        with pytest.raises(PermissionError):
            auth.rotate_key("b", "fresh")
        with pytest.raises(PermissionError):
            auth.provision_device("b", "BE", "test", "fresh")
        auth.provision_device("replacement", "BE", "test", "fresh")
        assert auth.start("replacement", key="fake-new")


def test_lost_witness_is_not_recreated(paths, tmp_path):
    with RegistryStore(*paths, create=True) as store:
        setup_registry(store)
    missing = tmp_path / "missing.db"
    with pytest.raises(StorageError):
        RegistryStore(paths[0], missing)
    assert not missing.exists()


def test_audit_failure_disables_authority(paths, monkeypatch):
    with RegistryStore(*paths, create=True) as store:
        auth = setup_registry(store)
        token = auth.start("a", key=KEYS["ref_a"])

        def fail(*args):
            raise sqlite3.OperationalError

        monkeypatch.setattr(store, "_write", fail)
        with pytest.raises(StorageError):
            auth.resolve("a", token)
        with pytest.raises(StorageError):
            auth.snapshot()


def test_recovery_image_keeps_only_registry_and_audit(paths, tmp_path):
    with RegistryStore(*paths, create=True) as store:
        auth = setup_registry(store)
        token = auth.start("a", key=KEYS["ref_a"])
        assert store.recovery_paths() == paths
        assert not store.has_pending_revocations()
        image = store.snapshot_bytes()
        assert token.encode() not in image
        assert all(value.encode() not in image for value in KEYS.values())
        expected = auth.snapshot()
    for operation in (store.snapshot_bytes, store.has_pending_revocations):
        with pytest.raises(StorageError):
            operation()
    target = tmp_path / "recovered.db"
    target.write_bytes(image)
    with RegistryStore(target, paths[1]) as restored:
        current = service(restored)
        assert current.snapshot() == expected
        with pytest.raises(PermissionError):
            current.resolve("a", token)
