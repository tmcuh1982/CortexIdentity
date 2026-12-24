from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from cortexidentity import Authority, SessionGuard


@pytest.fixture
def session():
    auth = Authority()
    token = auth.verify("a", auth.start("a", "PL"), "demo")
    return auth, token


@pytest.mark.parametrize("decision", [None, False, 1, "yes"])
def test_require_explicit_permission(session, decision):
    auth, token = session
    with pytest.raises(PermissionError):
        SessionGuard(auth, "a", token, allowed=lambda p: decision)


def test_no_public_task():
    auth = Authority()
    with pytest.raises(PermissionError):
        SessionGuard(auth, "a", auth.start("a", "PL"), allowed=lambda p: True)


def test_revocation_inside_decision(session):
    auth, token = session

    def policy(p):
        auth.revoke(p.person)
        return True

    with pytest.raises(PermissionError):
        SessionGuard(auth, "a", token, allowed=policy)


def test_expire_after_read():
    now = [0]
    auth = Authority(lambda: now[0])
    token = auth.verify("a", auth.start("a", "PL"), "demo")
    task = SessionGuard(auth, "a", token, allowed=lambda p: True)

    def read():
        now[0] = 300
        return "mock"

    with pytest.raises(PermissionError):
        task.stream(read, lambda _: pytest.fail(), lambda _: pytest.fail())


def test_stop_during_generation(session):
    auth, token = session
    task = SessionGuard(auth, "a", token, allowed=lambda p: True)

    def generate(_):
        task.cancel()
        yield "blocked"

    with pytest.raises(PermissionError):
        task.stream(list, generate, lambda _: pytest.fail())
    assert auth.resolve("a", token).authenticated


def test_replacement_during_read(session):
    auth, token = session
    task = SessionGuard(auth, "a", token, allowed=lambda p: True)

    def read():
        auth.verify("a", auth.start("a", "PL"), "demo")

    with pytest.raises(PermissionError):
        task.stream(read, lambda _: pytest.fail(), lambda _: pytest.fail())


def test_t12_simultaneous_conversations():
    auth = Authority()
    ready = Barrier(2, timeout=5)

    def run(site):
        token = auth.verify(site, auth.start(site, site), f"user-{site}")
        task = SessionGuard(
            auth,
            site,
            token,
            allowed=lambda p: p.site == site and p.person == f"user-{site}",
        )
        output = []

        def generate(value):
            ready.wait()
            if site == "BE":
                auth.interrupt("PL")
            ready.wait()
            yield value

        try:
            task.stream(lambda: site, generate, output.append)
        except PermissionError:
            assert site == "PL"
        return output

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(run, ["PL", "BE"])) == [[], ["BE"]]
