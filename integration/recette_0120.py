"""Mandatory production path checks in the locked five-package environment."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import count
from secrets import token_bytes
from uuid import uuid4

import httpx
import pytest
from cortexmemory import Access, Fact, Store
from cortexmemory.service import Device, Service
from cortexmemory.vault import Vault
from cortexpolicy import Grant, Policy
from cortexreachy import configure_resident

from tests.test_gateway import enroll, handshake
from tests.test_gateway import gateway as gateway  # noqa: PLC0414

from . import release
from .production import PrivacyControls, PrivateChannel, ProductionHost
from .test_gateway_robot import allowed, controls
from .test_household import MODEL
from .test_household import homes as homes  # noqa: PLC0414
from .test_household import local as local  # noqa: PLC0414


@pytest.fixture
def setup_host(gateway, local, monkeypatch, tmp_path):
    auth, context, provider = gateway
    phone = enroll(provider)
    seq = count(1)
    events = []
    flags = {"network": True, "physical": True, "purges": 0}

    def approve(challenge, options):
        events.append(challenge.operation)
        return phone.reply(options, count=next(seq))

    def catalog(_self, request):
        assert (
            request.method == "GET"
            and str(request.url) == "http://127.0.0.1:11434/api/tags"
        )
        return httpx.Response(200, json={"models": [local[2]]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", catalog)
    privacy = PrivacyControls(*([lambda: True] * 8))
    with privacy.open_store(
        tmp_path / "pilot.db",
        vault=Vault(token_bytes(32), tmp_path / "pilot-recovery.db"),
    ) as store:
        policy = Policy()
        memory = Service(store)
        device = Device(name="a", site="PL", room="test")
        key = memory.provision(device)
        configure_resident(
            Grant(person="demo", homes={"PL"}, read={"PL"}),
            policy,
            memory,
            recording=True,
        )
        access = Access(
            device="a",
            person="demo",
            site="PL",
            homes={"PL"},
            writable_homes={"PL"},
            private_channel=True,
            recording=True,
            expires=datetime.now(UTC) + timedelta(minutes=4),
        )
        notes = [
            store.create(
                access,
                Fact(text=scope, source="fixture"),
                uuid4(),
                scope=scope,
                confirmed=True,
            )
            for scope in ("private", "home")
        ]
        channel = PrivateChannel(
            lambda: True,
            approve,
            lambda person: person == "demo",
            allowed,
            lambda person, item: events.append((person, item.id)),
        )
        config = {
            "authority": auth,
            "privacy": privacy,
            "memory": memory,
            "policy": policy,
            "administrator": "demo",
            "phone": channel,
            "withdraw": lambda device: events.append(device) is None,
            "model": MODEL,
        }
        opening = {
            "device": device,
            "memory_key": key,
            "controls": controls(flags),
            "local_consent": True,
            "accept_peer": lambda: handshake(context, tmp_path, "robot"),
            "speak": events.append,
        }
        yield config, opening, flags, events, notes[0]


@pytest.mark.parametrize(
    "part",
    ["withdraw", "phone", "model", "authority", "administrator", "policy", "memory"],
)
def test_missing_host_dependency(setup_host, part):
    config, *_ = setup_host
    config[part] = None
    with pytest.raises(PermissionError):
        ProductionHost(**config)


@pytest.mark.parametrize(
    "part",
    ["tls", "consent", "network", "physical", "phone", "route", "voice", "controls"],
)
def test_fail_closed(setup_host, local, part):
    config, opening, flags, events, _ = setup_host
    if part == "tls":
        opening["accept_peer"] = lambda: None
    elif part == "consent":
        opening["local_consent"] = 1
    elif part == "phone":
        config["phone"] = replace(config["phone"], ready=lambda: False)
    elif part == "route":
        local[2]["digest"] = "b" * 64
    elif part == "voice":
        opening["speak"] = None
    elif part == "controls":
        opening["controls"] = None
    else:
        flags[part] = False
    with pytest.raises(PermissionError):
        ProductionHost(**config).open(**opening)
    assert not events
    assert flags["purges"] == (0 if part == "controls" else 2)


def test_production_turn(setup_host):
    config, opening, flags, events, item = setup_host
    host = ProductionHost(**config)
    turn = host.open(**opening)
    assert {name for name in dir(turn) if not name.startswith("_")} == {
        "login",
        "summary",
        "read_private",
        "close",
    }
    with pytest.raises(PermissionError):
        turn.summary("", "home")
    turn.login("demo")
    with pytest.raises(PermissionError):
        turn.summary("", "private")
    turn.summary("", "home")
    assert events[-1].startswith("home (PL, fixture, ")
    assert events[-1].endswith(" Europe/Warsaw, home)")
    turn.read_private(item.id, item.version)
    assert events[-1] == ("demo", item.id)
    host.revoke_device(console="a", target="a")
    assert events[-2].action == "revoke_device" and events[-2].resource == "a"
    assert events[-1] == "a" and flags["purges"] == 2
    with pytest.raises(PermissionError):
        turn.summary("", "home")


def test_no_administration_by_resident(setup_host):
    config, opening, _, events, _ = setup_host
    config["administrator"] = "owner"
    host = ProductionHost(**config)
    turn = host.open(**opening)
    turn.login("demo")
    with pytest.raises(PermissionError):
        host.revoke_device(console="a", target="a")
    assert events == [None]


def test_admin_needs_new_assertion(setup_host):
    config, opening, _, events, _ = setup_host
    approve = config["phone"].approve
    config["phone"] = replace(
        config["phone"],
        approve=lambda c, o: approve(c, o) if c.operation is None else "{}",
    )
    host = ProductionHost(**config)
    turn = host.open(**opening)
    turn.login("demo")
    with pytest.raises(PermissionError):
        host.revoke_device(console="a", target="a")
    assert events == [None]


def test_release_drift(monkeypatch):
    release.verify_release(sources=True)
    monkeypatch.setattr(release, "fingerprint", lambda _: "0" * 64)
    with pytest.raises(PermissionError):
        release.verify_release()


def test_metadata_drift(monkeypatch):
    import cortexmux

    monkeypatch.setattr(cortexmux, "__version__", "1.1.0")
    with pytest.raises(PermissionError):
        release.verify_release()


def test_loss_of_channel_after_start(setup_host):
    config, opening, _, events, item = setup_host
    state = [True]
    config["phone"] = replace(config["phone"], available=lambda _: state[0])
    turn = ProductionHost(**config).open(**opening)
    turn.login("demo")
    state[0] = False
    with pytest.raises(PermissionError):
        turn.read_private(item.id, item.version)
    assert events == [None]


def test_missing_vault(setup_host, tmp_path):
    config, *_ = setup_host
    with Store(tmp_path / "plain.db") as store:
        config["memory"] = Service(store)
        with pytest.raises(PermissionError):
            ProductionHost(**config)


@pytest.mark.parametrize("probe", ["encrypted_volume", "keys_available"])
def test_storage_lost(setup_host, probe):
    config, *_ = setup_host
    available = [True]
    config["privacy"] = replace(config["privacy"], **{probe: lambda: available[0]})
    host = ProductionHost(**config)
    available[0] = False
    assert not host._ready()
    with pytest.raises(PermissionError):
        host.resume()
    available[0] = True
    assert not host._ready()
    host.resume()
    assert host._ready()


def test_storage_probe_error_before_creation(tmp_path):
    def unavailable():
        raise OSError

    privacy = PrivacyControls(*([lambda: True] * 7), unavailable)
    vault = Vault(token_bytes(32), tmp_path / "recovery.db")
    with pytest.raises(PermissionError):
        privacy.open_store(tmp_path / "data.db", vault=vault)
    assert not list(tmp_path.iterdir())
