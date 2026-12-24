"""Offline cross-service recovery, time bounds and privacy interlocks."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from secrets import token_bytes
from uuid import uuid4

import pytest
from cortexmemory import Access, Fact, Store, Unavailable
from cortexmemory.obsidian import Projection
from cortexmemory.service import Device, Service
from cortexmemory.service import Policy as MemoryPolicy
from cortexmemory.vault import Vault
from cortexpolicy import Grant, Policy

from cortexidentity import (
    PhoneAuthority,
    ProvisionedAuthority,
    RegistryStore,
    RevocationPending,
    SimulatedPhone,
)
from cortexidentity.station import StationFleet

from . import recovery
from .production import ProductionHost
from .reachy import LinkedRobot
from .recette_0120 import gateway as gateway  # noqa: PLC0414
from .recette_0120 import homes as homes  # noqa: PLC0414
from .recette_0120 import local as local  # noqa: PLC0414
from .recette_0120 import setup_host as setup_host  # noqa: PLC0414
from .recovery import Archives, RecoveryError, maintenance
from .test_household import MODEL, summarize


@pytest.fixture
def clock(monkeypatch):
    class Clock(datetime):
        instant = datetime.now(UTC).replace(microsecond=0)

        @classmethod
        def now(cls, tz=None):
            return cls.instant

    monkeypatch.setattr(recovery, "datetime", Clock)
    return Clock


@pytest.fixture
def disks(tmp_path, monkeypatch):
    root = tmp_path / "archives"
    root.mkdir()
    witness = tmp_path / "witness.db"
    monkeypatch.setattr(recovery, "_volume", lambda p: {root: 1, witness: 2}.get(p, 3))
    vault = Vault(token_bytes(32), tmp_path / "journal.db")
    archives = Archives(root, token_bytes(32))
    with (
        RegistryStore(tmp_path / "live.db", witness, create=True) as identity,
        Store(tmp_path / "live-memory.db", vault=vault) as db,
    ):
        yield archives, identity, db, vault, witness


def test_separate_volumes_required(tmp_path):
    witness = tmp_path / "witness"
    witness.touch()
    with pytest.raises(RecoveryError):
        recovery.require_separation(tmp_path, witness, tmp_path)


def authority(identity):
    return ProvisionedAuthority(
        simulated_keys={"a": "fixture", "b": "another"}, store=identity
    )


def test_paired_recovery(disks, tmp_path, caplog, local):
    archives, identity, db, vault, witness = disks
    auth = authority(identity)
    auth.provision_device("a", "PL", "test", "a")
    auth.provision_device("b", "BE", "test", "b")
    auth.register_person("demo")
    auth.bind_revocations(
        Service(db), Policy(), extra={"station": StationFleet(lambda _: False)}
    )
    old = archives.save(identity, db)
    with pytest.raises(RevocationPending):
        auth.revoke_device("a")
    access = Access(
        device="b",
        person="demo",
        site="BE",
        homes={"BE"},
        writable_homes={"BE"},
        deletable_homes={"BE"},
        recording=True,
        expires=datetime.now(UTC) + timedelta(minutes=5),
    )
    marker = uuid4().hex
    gone = db.create(
        access,
        Fact(text=marker, source="fixture"),
        uuid4(),
        scope="home",
        confirmed=True,
    )
    keep = db.create(
        access,
        Fact(text="keep", source="fixture"),
        uuid4(),
        scope="home",
        confirmed=True,
    )
    current = archives.save(identity, db)
    assert marker.encode() not in current.read_bytes()
    db.forget(access, gone.id, 1, confirmed=True)
    db.close()
    identity.close()
    calls = []
    cache = [marker]

    def validate(registry, store):
        restored = authority(registry)
        with pytest.raises(RevocationPending):
            restored.start("a", "PL", key="fixture")
        restored.bind_revocations(
            Service(store),
            Policy(),
            extra={"station": StationFleet(lambda name: calls.append(name) is None)},
        )
        with pytest.raises(PermissionError):
            restored.start("a", "PL", key="fixture")
        with pytest.raises(Unavailable):
            store.history(access, gone.id)
        return store.search(access) == [keep]

    args = {
        "parent": tmp_path,
        "witness": witness,
        "vault": vault,
        "incident": datetime.now(UTC),
        "validate": validate,
        "purge_derivatives": lambda: cache.clear() is None,
    }
    with pytest.raises(RecoveryError):
        archives.recover(old, **args)
    assert calls == []
    with pytest.raises(RecoveryError):
        archives.recover(current, **{**args, "validate": lambda *_: True})
    assert not list(tmp_path.glob("recovered-*"))
    result = archives.recover(current, **args)
    print(
        f"Copie de {result.snapshot_age.total_seconds():.3f} s, paire validée en {result.elapsed.total_seconds():.3f} s"
    )
    assert calls == ["a"] and not cache
    assert result.snapshot_age <= timedelta(days=1) and result.elapsed < timedelta(
        hours=4
    )
    assert marker not in caplog.text
    for p in result.directory.iterdir():
        assert marker.encode() not in p.read_bytes()
    with (
        RegistryStore(result.directory / "identity.db", witness) as restored,
        Store(result.directory / "memory.db", vault=vault) as restored_memory,
    ):
        assert not restored.has_pending_revocations()
        assert restored_memory.search(access) == [keep]
        service = Service(restored_memory)
        policy = Policy()
        device = Device(name="b", site="BE", room="test")
        key = service.provision(device)
        phone = SimulatedPhone("demo")
        live = PhoneAuthority(
            simulated_keys={"a": "fixture", "b": key}, provider=phone, store=restored
        )
        assert live.snapshot().devices[0].status == "revoked"
        live.bind_revocations(
            service, policy, extra={"station": StationFleet(lambda _: True)}
        )
        policy.configure(Grant(person="demo", homes={"BE"}))
        service.configure(
            MemoryPolicy(
                person="demo", homes={"BE"}, recording=True, obsidian_homes={"BE"}
            )
        )
        robot = LinkedRobot(device, key, live, policy, service)
        robot.pair("demo", phone)
        with Projection(
            service, robot._request, tmp_path / "view", scope="home"
        ) as view:
            text = "".join(p.read_text() for p in view.root.rglob("*.md"))
            assert "keep" in text and marker not in text and str(gone.id) not in text
        lines = []
        summarize(robot, "", "home", MODEL, lines.append)
        assert lines == ["keep (BE, fixture)"]
        assert all(marker.encode() not in request.content for request in local[1])
        robot.close()


@pytest.mark.parametrize(
    "cause",
    [
        "damage",
        "wrong_key",
        "too_old",
        "slow",
        "future",
        "invalid_memory",
        "veto",
        "cache",
    ],
)
def test_failed_recovery(disks, tmp_path, cause, clock):
    archives, identity, db, vault, witness = disks
    path = archives.save(identity, db)
    db.close()
    identity.close()
    incident = clock.instant
    if cause == "damage":
        path.write_bytes(path.read_bytes()[:-1])
    elif cause == "wrong_key":
        archives = Archives(path.parent, token_bytes(32))
    elif cause == "invalid_memory":
        vault = Vault(token_bytes(32), vault.path)
    elif cause == "too_old":
        clock.instant += timedelta(days=1, seconds=1)
        incident = clock.instant
    elif cause == "future":
        incident += timedelta(seconds=1)
    elif cause == "slow":
        clock.instant += timedelta(hours=4)
    with pytest.raises(RecoveryError):
        archives.recover(
            path,
            parent=tmp_path,
            witness=witness,
            vault=vault,
            incident=incident,
            validate=lambda *_: cause != "veto",
            purge_derivatives=lambda: cause != "cache",
        )
    assert not list(tmp_path.glob("recovered-*"))


def test_authenticated_retention(disks, clock):
    archives, identity, db, *_ = disks
    old = archives.save(identity, db)
    unrelated = old.with_suffix(".txt")
    unrelated.touch()
    clock.instant += timedelta(days=29)
    recent = archives.save(identity, db)
    assert archives.rotate() == 0
    clock.instant += timedelta(days=1)
    assert archives.rotate() == 1
    assert recent.exists() and unrelated.exists() and not old.exists()


def test_daily_and_quarterly(clock):
    events = []
    args = {
        "last_backup": clock.instant,
        "last_drill": clock.instant,
        "backup": lambda: events.append("backup") is None,
        "drill": lambda: events.append("drill") is None,
        "rotate": lambda: events.append("rotate") or 0,
    }
    maintenance(**args)
    clock.instant += timedelta(days=1)
    maintenance(**args)
    clock.instant += timedelta(days=89)
    maintenance(**args)
    assert events == ["rotate", "backup", "rotate", "backup", "drill", "rotate"]
    with pytest.raises(RecoveryError):
        maintenance(**{**args, "drill": lambda: None})


@pytest.mark.parametrize(
    "probe",
    [
        "independent_storage",
        "cloud_disabled",
        "outbound_blocked",
        "content_logging_disabled",
        "private_cache",
        "purge_derivatives",
    ],
)
def test_unconfirmed_controls(setup_host, probe):
    config, *_ = setup_host
    config["privacy"] = replace(config["privacy"], **{probe: lambda: 1})
    with pytest.raises(PermissionError):
        ProductionHost(**config)


def test_wake_requires_new_conversation(setup_host, local):
    config, opening, flags, events, _ = setup_host
    cache = ["marker"]
    ready = [True]
    config["privacy"] = replace(
        config["privacy"],
        purge_derivatives=lambda: cache.clear() is None,
        outbound_blocked=lambda: ready[0],
    )
    host = ProductionHost(**config)
    turn = host.open(**opening)
    turn.login("demo")
    cache.append("marker")
    host.sleep()
    assert not cache and flags["purges"] == 2
    ready[0] = False
    with pytest.raises(PermissionError):
        host.resume()
    ready[0] = True
    host.resume()
    with pytest.raises(PermissionError):
        turn.summary("", "home")
    fresh = host.open(**opening)
    with pytest.raises(PermissionError):
        fresh.summary("", "home")
    fresh.login("demo")
    ready[0] = False
    with pytest.raises(PermissionError):
        fresh.summary("", "home")
    assert not local[1] and events == [None, None]


def test_purge_ack_retried_with_revocation(setup_host):
    config, opening, _, _, _ = setup_host
    confirmed = [True]
    config["privacy"] = replace(
        config["privacy"], purge_derivatives=lambda: confirmed[0]
    )
    host = ProductionHost(**config)
    turn = host.open(**opening)
    turn.login("demo")
    confirmed[0] = False
    with pytest.raises(RevocationPending):
        host.revoke_device(console="a", target="a")
    auth = config["authority"]
    assert [item.target for item in auth.pending_revocations] == ["station"]
    confirmed[0] = True
    auth.retry_revocations()
    assert not auth.pending_revocations
    with pytest.raises(PermissionError):
        turn.summary("", "home")


def test_isolation_lost_during_generation(setup_host, local):
    config, opening, _, events, _ = setup_host
    state = [True]
    config["privacy"] = replace(config["privacy"], private_cache=lambda: state[0])
    transport = local[-1]
    send = transport.handler

    def interrupt(request):
        result = send(request)
        if request.method == "POST":
            state[0] = False
        return result

    transport.handler = interrupt
    host = ProductionHost(**config)
    turn = host.open(**opening)
    turn.login("demo")
    with pytest.raises(PermissionError):
        turn.summary("", "home")
    assert events == [None]
    state[0] = True
    with pytest.raises(PermissionError):
        host.open(**opening)
