"""Interleaved authenticated conversations on a single local host, no real network."""

from dataclasses import replace
from datetime import UTC, datetime
from itertools import count
from time import perf_counter_ns
from uuid import uuid4

import pytest
from cortexmemory.simulation import Deposit
from cortexpolicy import Grant
from cortexreachy import configure_resident
from cortexreachy.personality import Preferences

from tests.test_gateway import Authenticator

from .recette_0120 import setup_host as base_host  # noqa: F401
from .recette_0150 import change
from .recette_0150 import gateway as gateway  # noqa: PLC0414
from .recette_0150 import homes as homes  # noqa: PLC0414
from .recette_0150 import lab as lab  # noqa: PLC0414
from .recette_0150 import local as local  # noqa: PLC0414


@pytest.fixture
def setup_host(base_host, gateway):  # noqa: F811
    auth, _, provider = gateway
    config, _, flags, *_ = base_host
    flags["be"] = flags.copy()
    auth.register_person("second")
    second = Authenticator()
    options = provider.begin_enrollment("second")
    provider.finish_enrollment("second", second.reply(options, count=0))
    seq = count(1)
    first = config["phone"]

    def approve(challenge, options):
        if challenge.person == "second":
            return second.reply(options, count=next(seq))
        return first.approve(challenge, options)

    config["phone"] = replace(
        first, approve=approve, available=lambda p: p in ("demo", "second")
    )
    return base_host


@pytest.fixture
def pair(lab, setup_host):
    _, connect, *_ = lab
    config = setup_host[0]
    configure_resident(
        Grant(
            person="second",
            homes={"BE"},
            common=True,
            common_list_read=True,
            common_list_write=True,
            message_send={"BE"},
            message_receive={"BE"},
            message_receipt={"BE"},
        ),
        config["policy"],
        config["memory"],
        recording=True,
        inbox=True,
    )
    return connect(), connect("BE", "second")


def test_two_dialogues(pair, lab, setup_host):
    pl, be = pair
    _, _, now, delivered, _ = lab
    for session, language in ((pl, "pl"), (be, "fr")):
        session.update_preferences(Preferences(), language, expected=0, confirmed=True)
    assert (pl.preferences().language, be.preferences().language) == ("pl", "fr")
    keys = []
    for sender, target, site in ((pl, "second", "BE"), (be, "demo", "PL")):
        keys.append(
            sender.send(
                Deposit(
                    operation=uuid4(),
                    recipient=target,
                    destination=site,
                    text=uuid4().hex,
                    confirmed=True,
                )
            )
        )
    now[0] = datetime.now(UTC)
    pl.arrive()
    be.arrive()
    assert [(person, event.id) for person, event in delivered] == [
        ("demo", keys[1]),
        ("second", keys[0]),
    ]
    assert not pl.receipt(keys[0]) and not be.receipt(keys[1])
    assert not any(event.text in str(setup_host[3]) for _, event in delivered)


def test_visibility(pair):
    times = []
    for i in range(100):
        sender, reader = pair if i % 2 == 0 else pair[::-1]
        item = change("shared_list")
        assert sender.apply(item, confirmed=True).status == "applied"
        start = perf_counter_ns()
        rows = reader.items("shared_list")
        assert sum(row.item == item.item for row in rows) == 1
        times.append(perf_counter_ns() - start)
    p95 = sorted(times)[94]
    print(f"Simulation PL–BE 100/100, p95 local {p95 / 1e6:.2f} ms")
    assert p95 < 5_000_000_000


def test_revoke_disconnected(pair, lab, setup_host):
    pl, be = pair
    host, connect, *_ = lab
    flags = setup_host[2]["be"]
    batch = (be.defer(change("shared_list"), confirmed=True, consent=True),)
    flags["network"] = False
    with pytest.raises(PermissionError):
        be.sync(batch)
    host.revoke_device(console="a", target="b")
    flags["network"] = True
    with pytest.raises(PermissionError):
        connect("BE", "second")
    with pytest.raises(PermissionError):
        be.sync(batch)
    assert not pl.items("shared_list")
    assert pl.apply(change("shared_list"), confirmed=True).status == "applied"
