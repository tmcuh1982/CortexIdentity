from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from cortexidentity import (
    PhoneAuthority,
    RegistryStore,
    RevocationPending,
    SimulatedPhone,
    StorageError,
)


class Service:
    def __init__(self):
        self.calls = []
        self.failure = False

    def revoke(self, subject):
        self.calls.append(subject)
        if self.failure:
            raise OSError("DO_NOT_RECORD")

    revoke_device = revoke
    revoke_person = revoke


def make(store=None):
    return PhoneAuthority(
        simulated_keys={"a": "fake-a", "b": "fake-b"},
        provider=SimulatedPhone("demo"),
        store=store,
    )


def provision(auth):
    auth.provision_device("a", "PL", "test", "a")
    auth.provision_device("b", "BE", "test", "b")
    auth.register_person("demo")


@pytest.mark.parametrize("failed", ["policy", "memory", "notifications"])
def test_restart_only_retries_unconfirmed(tmp_path, failed):
    paths = tmp_path / "registry.db", tmp_path / "witness.db"
    services = {name: Service() for name in ("policy", "memory", "notifications")}

    def bind(auth):
        auth.bind_revocations(
            services["memory"],
            services["policy"],
            extra={"notifications": services["notifications"]},
        )

    with RegistryStore(*paths, create=True) as store:
        auth = make(store)
        provision(auth)
        bind(auth)
        public = auth.start("a", key="fake-a")
        challenge = auth.begin_pairing("a", public, "demo")
        services[failed].failure = True
        with pytest.raises(RevocationPending):
            auth.suspend_person("demo")
        assert [i.target for i in auth.pending_revocations] == [failed]
        assert all(s.calls == ["demo"] for s in services.values())
        with pytest.raises(PermissionError):
            auth.exchange("a", public, challenge.code, "invalid")
        with pytest.raises(RevocationPending):
            auth.resume_person("demo")
    assert b"DO_NOT_RECORD" not in paths[0].read_bytes()
    with RegistryStore(*paths) as store:
        auth = make(store)
        with pytest.raises(RevocationPending):
            auth.start("a", key="fake-a")
        with pytest.raises(RevocationPending):
            auth.bind_revocations(services["memory"], services["policy"])
        with pytest.raises(RevocationPending):
            bind(auth)
        with pytest.raises(RevocationPending):
            auth.start("a", key="fake-a")
        services[failed].failure = False
        auth.retry_revocations()
        auth.retry_revocations()
        assert not auth.pending_revocations
        for name, service in services.items():
            assert len(service.calls) == (3 if name == failed else 1)
        token = auth.start("a", key="fake-a")
        with pytest.raises(PermissionError):
            auth.begin_pairing("a", token, "demo")
        auth.resume_person("demo")
        assert auth.begin_pairing("a", token, "demo")
    with RegistryStore(*paths) as store:
        auth = make(store)
        with pytest.raises(RevocationPending):
            auth.start("b", key="fake-b")
        bind(auth)
        assert not auth.pending_revocations


def test_device_failure_keeps_other_site_live():
    auth = make()
    provision(auth)
    memory, policy, queue = Service(), Service(), Service()
    auth.bind_revocations(memory, policy, extra={"queue": queue})
    token = auth.start("a", key="fake-a")
    other = auth.start("b", key="fake-b")
    memory.failure = True
    with pytest.raises(RevocationPending):
        auth.revoke_device("a")
    assert queue.calls == ["a"] and not policy.calls
    assert auth.resolve("b", other).site == "BE"
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
    with pytest.raises(PermissionError):
        auth.confirm_site("a", "PL", "test")
    memory.failure = False
    auth.retry_revocations()
    assert queue.calls == ["a"] and memory.calls == ["a", "a"]
    with pytest.raises(PermissionError):
        auth.start("a", key="fake-a")


def test_negative_ack_and_rebinding(monkeypatch):
    auth = make()
    provision(auth)
    memory, policy = Service(), Service()
    with pytest.raises(ValueError):
        auth.bind_revocations(memory, policy, extra={"policy": memory})
    auth.bind_revocations(memory, policy)
    with pytest.raises(PermissionError):
        auth.bind_revocations(Service(), policy)
    monkeypatch.setattr(memory, "revoke_person", lambda _: False)
    with pytest.raises(RevocationPending):
        auth.revoke("demo")
    token = auth.start("a", key="fake-a")
    with pytest.raises(RevocationPending):
        auth.begin_pairing("a", token, "demo")


def test_close_before_dispatch_and_do_not_hold_identity_lock(monkeypatch):
    auth = make()
    provision(auth)
    memory = Service()
    auth.bind_revocations(memory, Service())
    token = auth.start("a", key="fake-a")
    entered, release = Event(), Event()

    def slow(device):
        entered.set()
        assert release.wait(5)

    monkeypatch.setattr(memory, "revoke_device", slow)
    with ThreadPoolExecutor(max_workers=1) as pool:
        outcome = pool.submit(auth.revoke_device, "a")
        try:
            assert entered.wait(5)
            with pytest.raises(PermissionError):
                auth.resolve("a", token)
            with pytest.raises(RevocationPending):
                auth.retry_revocations()
        finally:
            release.set()
        outcome.result(timeout=5)
    assert not auth.pending_revocations


def test_crash_before_ack_replays_idempotent_target(tmp_path, monkeypatch):
    paths = tmp_path / "registry.db", tmp_path / "witness.db"
    memory, policy = Service(), Service()
    with RegistryStore(*paths, create=True) as store:
        auth = make(store)
        provision(auth)
        auth.bind_revocations(memory, policy)
        record = store._record

        def fail_on_ack(operation, *args):
            if operation == "ack_revocation":
                raise StorageError
            record(operation, *args)

        monkeypatch.setattr(store, "_record", fail_on_ack)
        with pytest.raises(StorageError):
            auth.revoke_device("a")
        with pytest.raises(StorageError):
            auth.start("b", key="fake-b")
    assert memory.calls == ["a"]
    with RegistryStore(*paths) as store:
        auth = make(store)
        auth.bind_revocations(memory, policy)
        assert memory.calls == ["a", "a"]
        assert not auth.pending_revocations
        with pytest.raises(PermissionError):
            auth.start("a", key="fake-a")
