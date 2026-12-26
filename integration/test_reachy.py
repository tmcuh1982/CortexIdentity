from uuid import uuid4

import pytest
from cortexmemory import Fact, Store, Unavailable
from cortexmemory.service import Device, Service
from cortexpolicy import Grant, Policy
from cortexreachy import configure_resident

from cortexidentity import Operation, PhoneAuthority, Principal, SimulatedPhone

from .reachy import LinkedRobot


@pytest.fixture
def homes(tmp_path, request):
    with Store(tmp_path / "fiction.db") as db:
        memory = Service(db)
        policy = Policy()
        sites = {"PL", "BE"}
        configure_resident(
            Grant(
                person="demo",
                homes=sites,
                read=sites,
                write=sites,
                correct=getattr(request, "param", set()),
            ),
            policy,
            memory,
            recording=True,
        )
        devices = [Device(name=s, site=s, room="test") for s in ("PL", "BE")]
        keys = {d.name: memory.provision(d) for d in devices}
        phone = SimulatedPhone("demo")
        auth = PhoneAuthority(simulated_keys=keys, provider=phone)
        auth.register_person("demo")
        robots = []
        for d in devices:
            auth.provision_device(d.name, d.site, d.room, d.name)
            robots.append(LinkedRobot(d, keys[d.name], auth, policy, memory))
        yield *robots, phone, auth, policy, memory


def test_t03_discretion_and_two_homes(homes):
    pl, be, phone, _, _, _ = homes
    refusal = be.agenda()
    with pytest.raises(PermissionError):
        be.respond("", "home", lambda _: pytest.fail(), lambda _: pytest.fail())
    pl.pair("demo", phone)
    assert be.agenda() == pl.agenda() == refusal
    be.pair("demo", phone)
    pl.remember(Fact(source="test", text="local"), uuid4(), "home", confirmed=True)
    lines = []
    pl.respond("", "home", lambda items: items, lines.append)
    assert lines == ["local (PL, test)"]
    assert be.recall("", "home") == []
    pl.revoke_person("demo")
    for robot in (pl, be):
        with pytest.raises(PermissionError):
            robot.recall("", "home")


def test_t06_interrupt_output(homes):
    pl, be, phone, *_ = homes
    for robot in (pl, be):
        robot.pair("demo", phone)
    output = []

    def emit(part):
        output.append(part)
        pl.reset()

    with pytest.raises(PermissionError):
        pl.respond("", "home", lambda _: ["one", "two"], emit)
    assert output == ["one"]
    assert be.recall("", "home") == []


@pytest.mark.parametrize("cause", ["identity", "memory", "policy", "disconnect"])
def test_t09_no_resume_after_loss(homes, cause):
    pl, _, phone, auth, policy, memory = homes
    pl.pair("demo", phone)

    def model(_):
        if cause == "identity":
            auth.revoke_device("PL")
        elif cause == "memory":
            memory.revoke_person("demo")
        elif cause == "policy":
            policy.revoke("demo")
        else:
            memory.disconnect("PL")
            memory.reconnect("PL")
        return ["blocked"]

    with pytest.raises((PermissionError, Unavailable)):
        pl.respond("", "home", model, lambda _: pytest.fail())


def test_failed_elevation_closes_both(homes):
    pl, _, phone, auth, _, memory = homes
    memory.revoke_person("demo")
    with pytest.raises(Unavailable):
        pl.pair("demo", phone)
    with pytest.raises(PermissionError):
        auth.resolve("PL", pl._token)
    with pytest.raises(Unavailable):
        memory.calendar_reply(pl._request)


def test_t05_t17_private_adapter_only(homes):
    pl, be, phone, _, _, _ = homes
    for robot in (pl, be):
        robot.pair("demo", phone)
    op = Operation(action="read", resource="event_1", recipient="demo", channel="phone")
    proof = pl.confirm_phone(op, phone)
    delivered = []

    def send(robot, online):
        robot.deliver_phone(
            op,
            proof,
            authorize=lambda p, o: p.person == o.recipient and o == op,
            available=lambda: online,
            deliver=lambda p, o: delivered.append((p.device, o.resource)),
        )

    with pytest.raises(PermissionError):
        send(pl, False)
    assert delivered == []
    send(pl, True)
    for robot in (be, pl):
        with pytest.raises(PermissionError):
            send(robot, True)
    assert delivered == [("PL", "event_1")]


def test_mismatched_memory_identity_never_reaches_model(homes):
    pl, be, phone, *_ = homes
    pl.pair("demo", phone)
    be.pair("demo", phone)
    pl._request = be._request
    with pytest.raises(PermissionError):
        pl.respond("", "home", lambda _: pytest.fail(), lambda _: pytest.fail())
    assert be.recall("", "home") == []


def test_t12_interleaved_sites(homes):
    pl, be, phone, *_ = homes
    for robot in (pl, be):
        robot.pair("demo", phone)
        robot.remember(
            Fact(source="test", text=robot.device.site), uuid4(), "home", confirmed=True
        )
    output = []

    def model(lines):
        be.respond("", "home", lambda items: items, output.append)
        return lines

    pl.respond("", "home", model, output.append)
    assert output == ["BE (BE, test)", "PL (PL, test)"]


def test_t09_disconnected_during_read(homes, monkeypatch):
    pl, _, phone, _, _, memory = homes
    pl.pair("demo", phone)
    search = memory.search

    def disconnect(*args, **kwargs):
        result = search(*args, **kwargs)
        memory.disconnect("PL")
        return result

    monkeypatch.setattr(memory, "search", disconnect)
    with pytest.raises((Unavailable, PermissionError)):
        pl.respond("", "home", lambda _: pytest.fail(), lambda _: pytest.fail())
    memory.reconnect("PL")
    with pytest.raises((Unavailable, PermissionError)):
        pl.recall("", "home")
    pl.reset()
    with pytest.raises(PermissionError):
        pl.recall("", "home")


def test_phone_policy_loss_after_confirmation(homes):
    pl, _, phone, _, _, _ = homes
    pl.pair("demo", phone)
    op = Operation(action="read", resource="event_2", recipient="demo", channel="phone")
    proof = pl.confirm_phone(op, phone)
    decisions = iter([True, False])
    with pytest.raises(PermissionError):
        pl.deliver_phone(
            op,
            proof,
            authorize=lambda *_: next(decisions),
            available=lambda: True,
            deliver=lambda *_: pytest.fail(),
        )


@pytest.mark.parametrize("scope", ["device", "person"])
def test_queued_speech_is_revoked_at_source(homes, scope):
    pl, be, phone, auth, policy, memory = homes
    for robot in (pl, be):
        robot.pair("demo", phone)
        key = robot.remember(
            Fact(source="test", text="local"), uuid4(), "home", confirmed=True
        )
        memory.enqueue(robot._request, key)
    if scope == "device":
        auth.revoke_device("PL")
        assert memory.speak(be._request) == "local"
    else:
        pl.revoke_person("demo")
        with pytest.raises(Unavailable):
            memory.speak(be._request)
        assert not policy.allows(
            Principal(device="BE", site="BE", person="demo"),
            "read",
            "home",
            origin="BE",
        )
    with pytest.raises(Unavailable):
        memory.speak(pl._request)
    with pytest.raises(PermissionError):
        pl.recall("", "home")


def test_revoke_purges_projection(homes, tmp_path):
    from cortexmemory.obsidian import Projection
    from cortexmemory.service import Policy as MemoryPolicy

    pl, _, phone, auth, _, memory = homes
    memory.configure(
        MemoryPolicy(
            person="demo",
            homes={"PL"},
            writable_homes={"PL"},
            obsidian_homes={"PL"},
            recording=True,
        )
    )
    pl.pair("demo", phone)
    pl.remember(Fact(source="test", text="local"), uuid4(), "home", confirmed=True)
    root = tmp_path / "view"
    with Projection(memory, pl._request, root, scope="home"):
        assert any(root.rglob("*.md"))
        auth.revoke_device("PL")
        assert not any(root.rglob("*.md"))


def test_memory_outage_blocks_output_until_retry(homes, monkeypatch):
    from cortexidentity import RevocationPending

    pl, _, phone, auth, _, memory = homes
    pl.pair("demo", phone)
    key = pl.remember(
        Fact(source="test", text="local"), uuid4(), "home", confirmed=True
    )
    memory.enqueue(pl._request, key)

    def unavailable(_):
        raise Unavailable

    def model(_):
        with monkeypatch.context() as patch:
            patch.setattr(memory, "revoke_device", unavailable)
            with pytest.raises(RevocationPending):
                auth.revoke_device("PL")
        return ["blocked"]

    with pytest.raises(PermissionError):
        pl.respond("", "home", model, lambda _: pytest.fail())
    auth.retry_revocations()
    with pytest.raises(Unavailable):
        memory.speak(pl._request)
