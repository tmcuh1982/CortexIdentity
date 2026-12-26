"""Authenticated PL/BE operations against local stores and synthetic phones."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_bytes
from uuid import uuid4

import pytest
from cortexmemory import Conflict, Unavailable
from cortexmemory.service import Device, Service
from cortexmemory.simulation import Deposit
from cortexmemory.vault import Vault
from cortexmemory.witness import FileWitness
from cortexpolicy import Grant
from cortexreachy import configure_resident
from cortexreachy.personality import JARVIS, Preferences
from cryptography.fernet import Fernet

from cortexidentity.provenance import zone
from tests.test_gateway import handshake

from .journal import Change, Journal
from .production import ProductionHost
from .recette_0120 import gateway as gateway  # noqa: PLC0414
from .recette_0120 import homes as homes  # noqa: PLC0414
from .recette_0120 import local as local  # noqa: PLC0414
from .recette_0120 import setup_host as setup_host  # noqa: PLC0414
from .test_gateway_robot import controls
from .workflows import Business


@pytest.fixture
def lab(setup_host, tmp_path, gateway):
    config, opening, flags, _, _ = setup_host
    auth, context, _ = gateway
    peer = handshake(context, tmp_path, "other")
    auth.provision_device(
        "b", "BE", "test", sha256(peer.getpeercert(binary_form=True)).hexdigest()
    )
    now = [datetime.now(UTC)]
    delivered = []

    def deliver(person, event):
        delivered.append((person, event))
        return flags.get("ack", True)

    args = (tmp_path / "journal", Fernet.generate_key(), FileWitness(tmp_path / "w"))
    journal = Journal(*args, create=True, deferred=True, clock=lambda: now[0])
    config["business"] = Business(journal, deliver)
    config["phone"] = replace(
        config["phone"],
        authorize=lambda p, op: (
            op.action in {"confirm_arrival", "schedule", "claim"}
            and op.recipient == p.person
            and op.channel == "phone"
        ),
    )
    sites = {"PL", "BE"}
    with config["privacy"].open_store(
        tmp_path / "data.db", vault=Vault(token_bytes(32), tmp_path / "recovery.db")
    ) as store:
        service = Service(store)
        config["memory"] = service
        opening["memory_key"] = service.provision(opening["device"])
        device = Device(name="b", site="BE", room="test")
        other = {
            **opening,
            "controls": controls(flags.get("be", flags)),
            "device": device,
            "memory_key": service.provision(device),
            "accept_peer": lambda: peer,
        }
        configure_resident(
            Grant(
                person="demo",
                homes=sites,
                list_read=sites,
                list_write=sites,
                common=True,
                common_list_read=True,
                common_list_write=True,
                message_send=sites,
                message_receive=sites,
                message_receipt=sites,
                reminder_schedule=sites,
                reminder_claim=sites,
            ),
            config["policy"],
            service,
            recording=True,
            inbox=True,
        )
        host = ProductionHost(**config)

        def connect(site="PL", person="demo"):
            turn = host.open(**(opening if site == "PL" else other))
            turn.login(person)
            return host.workflows(turn)

        yield host, connect, now, delivered, args


def change(scope="home_list"):
    return Change(
        operation=uuid4(), item=uuid4(), scope=scope, expected=0, text="fiction"
    )


def test_lists(lab):
    host, connect, _, _, args = lab
    pl = connect()
    assert "foyer PL" in pl.list_prompt("home_list")
    assert "24 h" in pl.list_prompt("shared_list", deferred=True)
    item = change()
    with pytest.raises(PermissionError):
        pl.apply(item)
    pl.apply(item, confirmed=True)
    shared = change("shared_list")
    pl.apply(shared, confirmed=True)
    be = connect("BE")
    assert not be.items("home_list")
    assert be.items("shared_list") == pl.items("shared_list")
    with pytest.raises(Conflict):
        pl.apply(item.model_copy(update={"operation": uuid4()}), confirmed=True)
    assert b"fiction" not in args[0].read_bytes()
    with Journal(*args).transaction() as state:
        assert len(state.entries) == 2
    host.sleep()
    with pytest.raises(PermissionError):
        pl.items("home_list")


def test_queue(lab):
    host, connect, now, _, args = lab
    pl = connect()
    with pytest.raises(PermissionError):
        pl.defer(change(), confirmed=True)
    batch = tuple(pl.defer(change(), confirmed=True, consent=True) for _ in range(3))
    assert all(b"fiction" not in token for token in batch)
    host.resume()
    with pytest.raises(PermissionError):
        pl.sync(batch)
    with pytest.raises(PermissionError):
        connect("BE").sync(batch)
    fresh = connect()
    receipts = fresh.sync(batch)
    assert [r.cursor for r in receipts] == [1, 2, 3]
    assert fresh.sync(batch) == receipts
    assert len(fresh.items("home_list")) == 3
    with pytest.raises(PermissionError):
        fresh.sync((batch[0][:-4],))
    with pytest.raises(PermissionError):
        Journal(*args).unpack(batch[0])
    later = fresh.defer(change(), confirmed=True, consent=True)
    now[0] += timedelta(hours=24)
    assert fresh.sync((later,))[0].status == "expired"
    Journal(*args).revoke_person("demo")
    with pytest.raises(PermissionError):
        fresh.sync(batch)


def test_arrival(lab, setup_host):
    _, connect, now, delivered, _ = lab
    be = connect("BE")
    message = Deposit(
        operation=uuid4(),
        recipient="demo",
        destination="PL",
        text="fiction",
        confirmed=True,
    )
    key = be.send(message)
    now[0] += timedelta(seconds=2)
    assert not be.receipt(key)
    be.arrive()
    assert not delivered
    pl = connect()
    setup_host[2]["ack"] = False
    with pytest.raises(Unavailable):
        pl.arrive()
    assert not be.receipt(key)
    setup_host[2]["ack"] = True
    pl.arrive()
    pl.arrive()
    assert not be.receipt(key)
    assert pl.receipt(key)
    assert [event.id for _, event in delivered] == [key, key]
    assert "fiction" not in str(setup_host[3])


def test_reminder(lab):
    _, connect, now, delivered, _ = lab
    pl = connect()
    key = uuid4()
    due = now[0] + timedelta(hours=2)
    pl.schedule(key, due.astimezone(zone("PL")), "fiction")
    with pytest.raises(Unavailable):
        pl.claim(key)
    now[0] = due
    with pytest.raises(Unavailable):
        connect("BE").claim(key)
    connect().claim(key)
    with pytest.raises(Unavailable):
        connect().claim(key)
    assert len(delivered) == 1


def test_profile(lab):
    host, connect, _, _, args = lab
    pl = connect()
    old = args[0].read_bytes()
    pl.update_preferences(Preferences(humour="mixed"), "pl", expected=0, confirmed=True)
    profile = JARVIS.model_copy(update={"version": "2", "name": "Test"})
    host.publish_profile(console="a", profile=profile)
    be = connect("BE")
    assert be.introduction().startswith("Je suis Test.")
    host.select_profile(console="a", version=JARVIS.version)
    assert be.profile() == JARVIS
    assert be.preferences().language == "pl"
    args[0].write_bytes(old)
    with pytest.raises(Unavailable):
        Journal(*args)


def test_restart(lab, setup_host, gateway, tmp_path):
    from cortexidentity import RegistryStore
    from cortexidentity.gateway import GatewayAuthority

    from .workflows import Outbox

    host, connect, now, _, args = lab
    config, opening, *_ = setup_host
    _, context, provider = gateway
    pl = connect()
    directory = tmp_path / "pending"
    directory.mkdir(mode=0o700)
    outbox = Outbox(directory)
    change1 = change()
    outbox.put(pl, change1, confirmed=True, consent=True)
    token = next(directory.iterdir()).read_bytes()
    receipt = pl.sync((token,))[0]
    for _ in range(3):
        assert pl.sync((token,)) == (receipt,)
    key = uuid4()
    due = now[0] + timedelta(hours=1)
    pl.schedule(key, due.astimezone(zone("PL")), "fiction")
    host.sleep()
    now[0] = due
    config["authority"]._store.close()
    with RegistryStore(tmp_path / "main.db", tmp_path / "witness.db") as store:
        config["authority"] = GatewayAuthority(
            context=context, provider=provider, store=store
        )
        config["business"] = replace(
            config["business"],
            journal=Journal(*args, deferred=True, clock=lambda: now[0]),
        )
        reboot = ProductionHost(**config)
        turn = reboot.open(**opening)
        with pytest.raises(PermissionError):
            reboot.workflows(turn)
        turn.login("demo")
        fresh = reboot.workflows(turn)
        assert Outbox(directory).flush(fresh) == (receipt,)
        assert not list(directory.iterdir())
        assert len(fresh.items("home_list")) == 1
        fresh.claim(key)
        outbox.put(
            fresh,
            change1.model_copy(update={"operation": uuid4()}),
            confirmed=True,
            consent=True,
        )
        outbox.put(fresh, change(), confirmed=True, consent=True)
        assert sorted(r.status for r in outbox.flush(fresh)) == ["applied", "conflict"]
        assert [p.suffix for p in directory.iterdir()] == [".conflict"]
        assert outbox.expire(datetime.now(UTC) + timedelta(days=1)) == 1


def test_revoke(lab, setup_host):
    host, connect, _, _, args = lab
    pl = connect()
    be = connect("BE")
    token = be.defer(change(), confirmed=True, consent=True)
    host.revoke_device(console="a", target="b")
    with pytest.raises(PermissionError):
        be.sync((token,))
    with Journal(*args).transaction() as state:
        assert state.device_epochs["b"] > 0
    assert not pl.items("home_list")
    setup_host[0]["policy"].revoke("demo")
    with pytest.raises(PermissionError):
        pl.apply(change(), confirmed=True)


def test_disabled_by_default(setup_host):
    config, opening, *_ = setup_host
    host = ProductionHost(**config)
    turn = host.open(**opening)
    turn.login("demo")
    with pytest.raises(PermissionError):
        host.workflows(turn)


def test_separate_permissions(lab, setup_host):
    host, connect, _, _, _ = lab
    old = connect()
    current = connect()
    with pytest.raises(PermissionError):
        old.preferences()
    config = setup_host[0]
    config["policy"].configure(Grant(person="demo", homes={"PL"}, list_read={"PL"}))
    assert not current.items("home_list")
    with pytest.raises(PermissionError):
        current.apply(change(), confirmed=True)
    with pytest.raises(PermissionError):
        current.items("shared_list")
    host.sleep()
    with pytest.raises(PermissionError):
        host.select_profile(console="a", version=JARVIS.version)


def test_disconnected(lab, setup_host):
    _, connect, now, _, _ = lab
    pl = connect()
    setup_host[2]["network"] = False
    with pytest.raises(PermissionError):
        pl.schedule(
            uuid4(), (now[0] + timedelta(minutes=1)).astimezone(zone("PL")), "fiction"
        )


@pytest.mark.parametrize("damage", [False, True])
def test_interrupted_publication(tmp_path, monkeypatch, damage):
    import os

    path = tmp_path / "journal"
    witness = FileWitness(tmp_path / "w")
    key = Fernet.generate_key()
    journal = Journal(path, key, witness, create=True)
    replace_file = os.replace

    def interrupt(source, target):
        if target == path:
            raise OSError
        replace_file(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", interrupt)
        with pytest.raises(Unavailable):
            journal.revoke_person("demo")
    latest = witness.read()
    (pending,) = tmp_path.glob("*.pending")
    if damage:
        pending.write_bytes(path.read_bytes())
        with pytest.raises(Unavailable):
            Journal(path, key, witness)
    else:
        with pytest.raises(Unavailable):
            Journal(path, Fernet.generate_key(), witness)
        with Journal(path, key, witness).transaction() as state:
            assert state.user_epochs == {"demo": 1}
        assert not pending.exists()
    assert witness.read() == latest


def test_interrupted_creation(tmp_path, monkeypatch):
    import os

    path = tmp_path / "journal"
    args = path, Fernet.generate_key(), FileWitness(tmp_path / "w")
    link = os.link

    def interrupt(source, target):
        if target == path:
            raise OSError
        link(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", interrupt)
        with pytest.raises(Unavailable):
            Journal(*args, create=True)
    Journal(*args)
    assert path.is_file()
