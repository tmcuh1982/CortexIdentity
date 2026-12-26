from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import httpx
import pytest

from web.identity import Account, Identity, WebAuthority
from web.sites import Page, Site, site_a, site_b


def grant(site, action="read"):
    site.permissions.add((Account(site.origin, "alex"), site.operation(action)))


def get(site, token, **headers):
    with httpx.Client(transport=httpx.WSGITransport(app=site)) as client:
        return client.get(
            site.origin + "/record",
            headers={"Cookie": "__Host-session=" + token, **headers},
        )


def test_independent_sites():
    a, b = site_a(), site_b()
    first, second = a.login("alex"), b.login("alex")
    grant(a)
    response = get(a, first)
    assert response.text == "Atlas fictif"
    assert response.headers["cache-control"] == "no-store"
    assert get(b, second).status_code == 403
    b.permissions.update(a.permissions)
    assert get(b, second).status_code == 403
    grant(b)
    assert get(b, first).status_code == get(a, second).status_code == 403
    assert get(a, first, Host=b.host).status_code == 403
    assert get(b, b.login("other")).status_code == 403
    with pytest.raises(PermissionError):
        b.authority.resolve(first, b.origin)
    with pytest.raises(PermissionError):
        a.authority.resolve(first, b.origin)
    a.online = False
    assert get(a, first).status_code == 403
    assert get(b, second).text == "Boussole fictive"
    fresh = b.login("alex")
    grant(b, "correct")
    b.correct(fresh, b.provider.approve(b.begin(fresh)))
    assert b.version == 2 and a.version == 1


def test_proof_is_local_and_single_use():
    a, b = site_a(), site_b()
    first, second = a.login("alex"), b.login("alex")
    for site in (a, b):
        grant(site, "correct")
    proof = a.provider.approve(a.begin(first))
    b.begin(second)
    with pytest.raises(PermissionError):
        b.correct(second, proof)
    assert b.version == 1
    operation = a.operation("correct")

    def submit(_):
        try:
            a.authority.consume_confirmation(first, proof, operation)
            return True
        except PermissionError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(submit, range(2))) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"version": 2},
        {"resource": "other"},
        {"action": "delete"},
        {"recipient": "other"},
        {"channel": "voice"},
    ],
)
def test_operation_binding(change):
    site = site_a()
    token = site.login("alex")
    grant(site, "correct")
    challenge = site.begin(token)
    with pytest.raises(PermissionError):
        site.authority.consume_confirmation(
            token,
            site.provider.approve(challenge),
            replace(challenge.operation, **change),
        )


def test_same_user_other_session_and_refusal():
    site = site_a()
    token, other = site.login("alex"), site.login("alex")
    grant(site, "correct")
    proof = site.provider.approve(site.begin(token))
    site.begin(other)
    with pytest.raises(PermissionError):
        site.correct(other, proof)
    with pytest.raises(PermissionError):
        site.correct(token, "refused")
    assert site.version == 1 and site.content == "Atlas fictif"


@pytest.mark.parametrize("scope", ["session", "device", "account", "credential"])
def test_open_page_and_pending_work(scope):
    site = site_a()
    token = site.login("alex")
    grant(site)
    grant(site, "correct")
    proof = site.provider.approve(site.begin(token))
    page = Page()

    def fetch():
        return b"".join(site.stream(token)).decode()

    page.refresh(fetch)
    assert page.text
    stream = iter(site.stream(token))
    assert next(stream) == b"Atlas"
    current = site.authority.resolve(token, site.origin)
    target = (
        current.reference if scope == "session" else getattr(current.identity, scope)
    )
    site.authority.revoke(target, scope)
    assert list(stream) == []
    page.refresh(fetch)
    assert page.text == "" and get(site, token).content == b""
    with pytest.raises(PermissionError):
        site.correct(token, proof)
    assert site.version == 1
    if scope == "session":
        assert get(site, site.login("alex")).status_code == 200
    else:
        with pytest.raises(PermissionError):
            site.login("alex")


def test_deadlines():
    now = 0
    site = Site("a.test", "Example", lambda: now)
    token = site.login("alex")
    grant(site, "correct")
    grant(site)
    proof = site.provider.approve(site.begin(token))
    now = 60
    with pytest.raises(PermissionError):
        site.correct(token, proof)
    now = 299
    assert get(site, token).status_code == 200
    challenge = site.begin(token)
    assert challenge.expires_at == 300
    now = 300
    assert get(site, token).status_code == 403
    with pytest.raises(PermissionError):
        site.correct(token, site.provider.approve(challenge))
    with pytest.raises(PermissionError):
        site.begin(token)


def test_revoke_during_verification():
    def verify(challenge, proof):
        authority.revoke(challenge.session.reference, "session")
        return True

    authority = WebAuthority("https://a.test", verify)
    token = authority.open_verified(
        Identity(Account("issuer", "alex"), "phone", "key", "simulation")
    )
    op = site_a().operation("correct")
    authority.begin_confirmation(token, op)
    with pytest.raises(PermissionError):
        authority.consume_confirmation(token, "fixture", op)


def test_disconnect_masks_page():
    page = Page()
    page.refresh(lambda: "Example")

    def disconnected():
        raise ConnectionError

    page.refresh(disconnected)
    assert not page.text


def test_http_revocation_between_chunks():
    site = site_b()
    grant(site)
    token = site.login("alex")
    with (
        httpx.Client(transport=httpx.WSGITransport(app=site)) as client,
        client.stream(
            "GET",
            site.origin + "/record",
            headers={"Cookie": "__Host-session=" + token},
        ) as response,
    ):
        chunks = response.iter_bytes()
        assert next(chunks) == b"Boussole"
        site.authority.revoke("phone", "device")
        assert list(chunks) == []


@pytest.mark.parametrize("change", ["version", "permissions"])
def test_change_during_verification(change):
    site = site_a()

    def verify(challenge, proof):
        if change == "version":
            site.version += 1
        else:
            site.permissions.clear()
        return True

    site.authority = WebAuthority(site.origin, verify)
    grant(site, "correct")
    token = site.login("alex")
    site.begin(token)
    with pytest.raises(PermissionError):
        site.correct(token, "fixture")
    assert site.content == "Atlas fictif"
