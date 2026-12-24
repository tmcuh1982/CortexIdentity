from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from pydantic import ValidationError

from cortexidentity import Authority, Name, Principal, Site


def test_public_contract():
    device: Name = "robot"
    site: Site = "PL"
    auth = Authority()
    p = auth.resolve(device, auth.start(device, site))
    assert not p.authenticated
    assert p.model_dump() == {"device": device, "site": site, "person": None}
    with pytest.raises(ValidationError):
        p.person = "demo"
    with pytest.raises(ValidationError):
        Principal(device=device, site=site, role="admin")


@pytest.mark.parametrize("device,site", [("", "BE"), ("a" * 65, "PL"), ("a", "FR")])
def test_invalid_binding(device, site):
    with pytest.raises(ValidationError):
        Authority().start(device, site)


def test_replace_then_end():
    auth = Authority()
    old = auth.verify("a", auth.start("a", "PL"), "demo")
    new = auth.start("a", "BE")
    with pytest.raises(PermissionError):
        auth.resolve("a", old)
    assert auth.resolve("a", new) == Principal(device="a", site="BE")
    auth.end("a")
    auth.end("a")
    with pytest.raises(PermissionError):
        auth.resolve("a", new)
    with pytest.raises(PermissionError):
        auth.interrupt("a")


def test_verify_requires_public_and_valid_identity():
    auth = Authority()
    public = auth.start("a", "BE")
    with pytest.raises(PermissionError):
        auth.verify("a", public, "")
    with pytest.raises(ValidationError):
        auth.verify("a", public, "invalid person")
    token = auth.verify("a", public, "demo")
    with pytest.raises(PermissionError):
        auth.verify("a", token, "other")
    assert auth.resolve("a", token).person == "demo"


@pytest.mark.parametrize("bad", ["", "é", None, b"wrong"])
def test_malformed_token(bad):
    auth = Authority()
    token = auth.start("a", "PL")
    with pytest.raises(PermissionError):
        auth.resolve("a", bad)
    assert not auth.resolve("a", token).authenticated


def test_expiration_is_absolute_from_rotation():
    now = 0
    auth = Authority(lambda: now)
    public = auth.start("a", "PL")
    now = 299
    token = auth.verify("a", public, "demo")
    now = 598.99
    assert auth.resolve("a", token).authenticated
    now = 599
    with pytest.raises(PermissionError):
        auth.resolve("a", token)


@pytest.mark.parametrize("operation", ["interrupt", "verify"])
def test_expired_session_cannot_be_renewed(operation):
    now = 0
    auth = Authority(lambda: now)
    token = auth.start("a", "BE")
    now = 300
    with pytest.raises(PermissionError):
        if operation == "interrupt":
            auth.interrupt("a")
        else:
            auth.verify("a", token, "demo")


def test_revoke_across_sites_preserves_other_sessions():
    auth = Authority()
    a = auth.verify("a", auth.start("a", "PL"), "demo")
    b = auth.verify("b", auth.start("b", "BE"), "demo")
    c = auth.verify("c", auth.start("c", "BE"), "other")
    d = auth.start("d", "PL")
    with pytest.raises(PermissionError):
        auth.resolve("b", a)
    auth.revoke("demo")
    for device, token in [("a", a), ("b", b)]:
        with pytest.raises(PermissionError):
            auth.resolve(device, token)
    assert auth.resolve("c", c).person == "other"
    assert not auth.resolve("d", d).authenticated


@pytest.mark.parametrize("authenticated", [True, False])
def test_interrupt_rotates_and_preserves_site(authenticated):
    auth = Authority()
    token = auth.start("a", "BE")
    if authenticated:
        token = auth.verify("a", token, "demo")
    public = auth.interrupt("a")
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
    assert auth.resolve("a", public) == Principal(device="a", site="BE")


@pytest.mark.parametrize("interrupt", [False, True])
def test_concurrent_transitions(interrupt):
    auth = Authority()
    public = auth.start("a", "PL")
    ready = Barrier(2, timeout=5)

    def transition(person):
        ready.wait()
        if interrupt and person == "second":
            return auth.interrupt("a")
        try:
            return auth.verify("a", public, person)
        except PermissionError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(transition, ["first", "second"])
    if interrupt:
        assert not auth.resolve("a", second).authenticated
        if first is not None:
            with pytest.raises(PermissionError):
                auth.resolve("a", first)
    else:
        assert (first is None) != (second is None)
        assert auth.resolve("a", first or second).person == (
            "first" if first else "second"
        )
    with pytest.raises(PermissionError):
        auth.resolve("a", public)


def test_interrupt_fails_closed_when_clock_is_invalid():
    now = 0.0
    auth = Authority(lambda: now)
    token = auth.verify("a", auth.start("a", "PL"), "demo")
    now = float("nan")
    with pytest.raises(PermissionError):
        auth.interrupt("a")
    now = 1.0
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
