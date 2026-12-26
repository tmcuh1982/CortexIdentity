"""Two real TLS handshakes and WebAuthn signatures, no external services."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from itertools import count
from uuid import uuid4

import pytest
from cortexmemory import Access, Fact, Store, Unavailable
from cortexmemory.service import Device, Service
from cortexpolicy import Grant, Policy
from cortexreachy import configure_resident

from cortexidentity import SimulatedPhone
from cortexidentity.revocation import RevocationPending
from cortexidentity.station import Controls, StationFleet

pytest.importorskip("webauthn")
from tests.test_gateway import enroll, handshake
from tests.test_gateway import gateway as gateway  # noqa: PLC0414 - pytest fixture

from .gateway import GatewayRobot


@pytest.fixture
def lab(gateway, tmp_path, request):
    auth, context, provider = gateway
    phone = enroll(provider)
    counter = count(1)

    def approve(challenge, options):
        return phone.reply(options, count=next(counter))

    peers = [handshake(context, tmp_path, n) for n in ("robot", "other")]
    auth.provision_device(
        "b", "BE", "test", sha256(peers[1].getpeercert(binary_form=True)).hexdigest()
    )
    with Store(tmp_path / "lab.db") as db:
        memory = Service(db)
        policy = Policy()
        sites = {"PL", "BE"}
        configure_resident(
            Grant(
                person="demo",
                homes=sites,
                read=sites,
                write=sites,
                common=True,
                common_read=True,
                common_write=True,
            ),
            policy,
            memory,
            recording=True,
        )
        state = (
            request.getfixturevalue("hardware")
            if "hardware" in request.fixturenames
            else None
        )
        if state is not None:
            fleet = StationFleet(lambda name: state[name]["withdraw"])
            auth.bind_revocations(memory, policy, extra={"station": fleet})
        robots = []
        for device, site, peer in zip(("a", "b"), ("PL", "BE"), peers, strict=True):
            d = Device(name=device, site=site, room="test")
            station = None
            if state is not None:
                flags = state[device]
                station = fleet.prepare(device, controls(flags))
                station.arm(local_consent=True)
            robots.append(
                GatewayRobot(
                    d,
                    memory.provision(d),
                    auth,
                    policy,
                    memory,
                    peer=peer,
                    station=station,
                )
            )
        item = db.create(
            Access(
                person="demo",
                device="a",
                site="PL",
                recording=True,
                private_channel=True,
                expires=datetime.now(UTC) + timedelta(minutes=5),
            ),
            Fact(text="synthetic", source="test"),
            uuid4(),
            confirmed=True,
        )
        yield *robots, auth, memory, policy, approve, item


def allowed(p, operation):
    return (
        operation.action == "read_private"
        and operation.recipient == p.person
        and operation.channel == "phone"
    )


def test_public_pairing_and_shared_data(lab):
    pl, be, auth, memory, _, approve, item = lab
    original = memory.session_binding(pl._request)
    with pytest.raises(PermissionError):
        pl.pair("demo", SimulatedPhone("demo"))
    with pytest.raises(PermissionError):
        pl.recall("", "shared")
    pl.login("demo", approve)
    assert memory.session_binding(pl._request).expires == original.expires
    be.login("demo", approve)
    pl.remember(Fact(text="test", source="lab"), uuid4(), "shared", confirmed=True)
    lines = []
    be.respond("", "shared", lambda rows: rows, lines.append)
    assert lines == ["test (PL, lab)"]
    assert item.fact.text not in repr(lines)
    with pytest.raises(PermissionError):
        auth.resolve_peer(be._peer, "a", pl._token)


def test_t05_exact_private_delivery_and_no_replay(lab):
    pl, be, _, _, _, approve, item = lab
    for robot in (pl, be):
        robot.login("demo", approve)
    sent = []
    replies = []

    def sign(challenge, opts):
        assert challenge.operation.resource == f"{item.id.hex}_{item.version}"
        replies.append(approve(challenge, opts))
        return replies[-1]

    def send(robot, callback):
        robot.read_private(
            item.id,
            item.version,
            approve=callback,
            authorize=allowed,
            available=lambda: True,
            deliver=sent.append,
        )

    send(be, sign)
    for robot in (pl, be):
        with pytest.raises(PermissionError):
            send(robot, lambda *_: replies[0])
    assert sent == [item]


@pytest.mark.parametrize(
    "event", ["phone", "rights", "revocation", "reset", "revision"]
)
def test_t17_no_release_after_change(lab, monkeypatch, event):
    pl, _, auth, memory, _, approve, item = lab
    pl.login("demo", approve)
    available = True
    access = True
    read = memory.phone_read

    def changed(*args):
        nonlocal available, access
        result = read(*args)
        if event == "phone":
            available = False
        if event == "rights":
            access = False
        if event == "revocation":
            auth.revoke_device("a")
        if event == "reset":
            pl.reset()
        return result

    monkeypatch.setattr(memory, "phone_read", changed)
    with pytest.raises(PermissionError):
        pl.read_private(
            item.id,
            2 if event == "revision" else 1,
            approve=approve,
            authorize=lambda p, o: access and allowed(p, o),
            available=lambda: available,
            deliver=lambda _: pytest.fail(),
        )
    if event == "reset":
        assert not pl._principal().authenticated


def test_unavailable_phone_never_reads(lab, monkeypatch):
    pl, _, _, memory, _, approve, item = lab
    pl.login("demo", approve)
    monkeypatch.setattr(memory, "phone_read", lambda *_: pytest.fail())
    with pytest.raises(PermissionError):
        pl.read_private(
            item.id,
            1,
            approve=lambda *_: pytest.fail(),
            authorize=allowed,
            available=lambda: False,
            deliver=lambda _: pytest.fail(),
        )


@pytest.mark.parametrize("event", ["reset", "disconnect", "policy", "rotate"])
def test_t06_t09_stop_at_fragment(lab, event):
    pl, be, auth, memory, policy, approve, _ = lab
    pl.login("demo", approve)
    token = pl._token
    output = []

    def emit(part):
        output.append(part)
        if event == "reset":
            pl.reset()
        if event == "disconnect":
            memory.disconnect("PL")
            memory.reconnect("PL")
        if event == "policy":
            policy.revoke("demo")
        if event == "rotate":
            auth.rotate_key("a", "e" * 64)

    with pytest.raises(PermissionError):
        pl.respond("", "home", lambda _: ["one", "two"], emit)
    assert output == ["one"]
    if event != "policy":
        with pytest.raises(PermissionError):
            auth.resolve("a", token)
    assert not be._principal().authenticated


def test_monotonic_deadline_survives_elevation(lab, monkeypatch):
    pl, _, auth, memory, _, approve, _ = lab
    now = [0.0]
    monkeypatch.setattr(auth, "_clock", lambda: now[0])
    monkeypatch.setattr(auth._passkeys, "_clock", lambda: now[0])
    pl.reset()
    now[0] = 285
    pl.login("demo", approve)
    request = pl._request
    now[0] = 300
    with pytest.raises(PermissionError):
        pl.recall("", "home")
    with pytest.raises(Unavailable):
        memory.session_binding(request)


def test_memory_expiry_closes_identity(lab, monkeypatch):
    pl, _, auth, memory, _, approve, _ = lab
    pl.login("demo", approve)
    expiry = memory.session_binding(pl._request).expires

    class Clock:
        @staticmethod
        def now(tz):
            return expiry

    monkeypatch.setattr("cortexmemory.service.datetime", Clock)
    with pytest.raises(PermissionError):
        pl.recall("", "home")
    with pytest.raises(PermissionError):
        auth.resolve("a", pl._token)


def test_confirmation_expired_during_read(lab, monkeypatch):
    pl, _, auth, memory, _, approve, item = lab
    now = [0.0]
    monkeypatch.setattr(auth, "_clock", lambda: now[0])
    monkeypatch.setattr(auth._passkeys, "_clock", lambda: now[0])
    pl.reset()
    pl.login("demo", approve)
    read = memory.phone_read

    def delayed(*args):
        result = read(*args)
        now[0] = 60
        return result

    monkeypatch.setattr(memory, "phone_read", delayed)
    with pytest.raises(PermissionError):
        pl.read_private(
            item.id,
            1,
            approve=approve,
            authorize=allowed,
            available=lambda: True,
            deliver=lambda _: pytest.fail(),
        )
    assert pl._principal().person == "demo"


def test_replaced_connection_cleanup_preserves_new_session(lab):
    pl, _, auth, memory, policy, approve, _ = lab
    pl.login("demo", approve)
    replacement = GatewayRobot(pl.device, pl._key, auth, policy, memory, peer=pl._peer)
    with pytest.raises(PermissionError):
        pl.recall("", "home")
    replacement.login("demo", approve)
    pl.close()
    assert replacement.recall("", "home") == []


def test_revoke_during_web_authentication(lab):
    pl, be, auth, memory, _, approve, _ = lab

    def revoke(challenge, options):
        signed = approve(challenge, options)
        auth.revoke_device("a")
        return signed

    with pytest.raises(PermissionError):
        pl.login("demo", revoke)
    with pytest.raises(Unavailable):
        memory.session_binding(pl._request)
    be.login("demo", approve)
    assert be._principal().person == "demo"


def controls(flags):
    def purge():
        flags["purges"] += 1
        return True

    return Controls(
        *([lambda: True] * 4),
        purge,
        lambda: True,
        lambda: flags["physical"],
        lambda: flags["network"],
    )


@pytest.fixture
def hardware():
    return {
        d: {"physical": True, "network": True, "withdraw": True, "purges": 0}
        for d in ("a", "b")
    }


@pytest.mark.parametrize("field", ["physical", "network"])
def test_cut_during_speech(lab, hardware, field):
    pl, be, _, memory, _, approve, _ = lab
    flags = hardware["a"]
    for robot in (pl, be):
        robot.login("demo", approve)
    lines = []

    def emit(line):
        lines.append(line)
        flags[field] = False

    with pytest.raises(PermissionError):
        pl.respond("", "shared", lambda _: ["one", "two"], emit)
    assert lines == ["one"] and flags["purges"] == 2
    flags[field] = True
    with pytest.raises(PermissionError):
        pl.reset()
    with pytest.raises(Unavailable):
        memory.session_binding(pl._request)
    assert be.recall("", "shared") == []


def test_network_ack_and_retry(lab, hardware):
    pl, be, auth, _, _, approve, _ = lab
    flags = hardware["a"]
    for robot in (pl, be):
        robot.login("demo", approve)
    flags["withdraw"] = False
    with pytest.raises(RevocationPending):
        auth.revoke_device("a")
    assert [item.target for item in auth.pending_revocations] == ["station"]
    assert flags["purges"] == 2
    flags["withdraw"] = True
    auth.retry_revocations()
    assert not auth.pending_revocations
    with pytest.raises(PermissionError):
        pl.reset()
    assert be.recall("", "shared") == []
    auth.revoke("demo")
    with pytest.raises(PermissionError):
        be.reset()


def test_private_stop_during_phone_approval(lab, hardware):
    pl, _, _, _, _, approve, item = lab
    pl.login("demo", approve)

    def interrupt(challenge, options):
        signed = approve(challenge, options)
        hardware["a"]["physical"] = None
        return signed

    with pytest.raises(PermissionError):
        pl.read_private(
            item.id,
            item.version,
            approve=interrupt,
            authorize=allowed,
            available=lambda: True,
            deliver=lambda _: pytest.fail(),
        )
    assert hardware["a"]["purges"] == 2


def test_close_stops_and_never_resumes(lab, hardware):
    pl, _, _, memory, _, approve, _ = lab
    pl.login("demo", approve)
    pl.close()
    pl.close()
    assert hardware["a"]["purges"] == 2
    with pytest.raises(Unavailable):
        memory.session_binding(pl._request)
    with pytest.raises(PermissionError):
        pl.reset()
