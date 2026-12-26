import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from test_gateway import HOST, Authenticator

from web.cortexidentity_web.http import Adapter
from web.cortexidentity_web.identity import Operation
from web.cortexidentity_web.pilot import Pilot


def provision(p):
    phone = Authenticator()
    options = p.bootstrap("alex")
    p.enroll("alex", phone.reply(options, count=0))
    return phone, json.loads(options)["user"]["id"]


def sign(phone, options, handle, **kw):
    assertion = json.loads(phone.reply(options, count=0, **kw))
    assertion["response"]["userHandle"] = handle
    return json.dumps(assertion)


def login(p, phone, handle, **kw):
    ticket, options = p.login_options()
    return p.login(ticket, sign(phone, options, handle, **kw))


@pytest.fixture
def pilot():
    return Pilot(HOST)


@pytest.mark.parametrize(
    "params", [{"origin": "https://other.test"}, {"flags": 1}, {"cross": True}]
)
def test_bad_login(pilot, params):
    phone, handle = provision(pilot)
    with pytest.raises(PermissionError):
        login(pilot, phone, handle, **params)


def test_wrong_handle_replay_and_unknown_credential(pilot):
    phone, handle = provision(pilot)
    for device, user in [(phone, "AAAA"), (Authenticator(), handle)]:
        with pytest.raises(PermissionError):
            login(pilot, device, user)
    ticket, options = pilot.login_options()
    proof = sign(phone, options, handle)
    pilot.login(ticket, proof)
    with pytest.raises(PermissionError):
        pilot.login(ticket, proof)


def add_backup(p, token, phone):
    options = p.manage(token, "add")
    registration = p.manage(token, "add", phone.reply(options, count=0))
    backup = Authenticator()
    p.enroll("alex", backup.reply(registration, count=0), token)
    return backup


def test_recovery(pilot):
    phone, handle = provision(pilot)
    old = login(pilot, phone, handle)
    backup = add_backup(pilot, old, phone)
    fresh = login(pilot, backup, handle)
    pending = pilot.manage(old, "add")
    options = pilot.manage(fresh, "recover")
    pilot.manage(fresh, "recover", backup.reply(options, count=0))
    for token in [old, fresh]:
        with pytest.raises(PermissionError):
            pilot.session(token)
    with pytest.raises(PermissionError):
        pilot.manage(old, "add", phone.reply(pending, count=0))
    with pytest.raises(PermissionError):
        login(pilot, phone, handle)
    assert login(pilot, backup, handle)


def test_removal_cancels_pending_job(pilot):
    phone, handle = provision(pilot)
    token = login(pilot, phone, handle)
    backup = add_backup(pilot, token, phone)
    operation = Operation("edit", "item", 1, "alex", "web")
    proof = phone.reply(pilot.begin(token, operation), count=0)
    pilot.remove("alex", phone.identifier)
    with pytest.raises(PermissionError):
        pilot.execute(token, operation, proof, lambda *_: True, lambda _: pytest.fail())
    assert login(pilot, backup, handle)


def test_expiration():
    now = 0
    p = Pilot(HOST, lambda: now)
    phone, handle = provision(p)
    token = login(p, phone, handle)
    options = p.manage(token, "add")
    now = 60
    with pytest.raises(PermissionError):
        p.manage(token, "add", phone.reply(options, count=0))
    now = 119
    p.session(token)
    now = 120
    with pytest.raises(PermissionError):
        p.session(token)
    token = login(p, phone, handle)
    for now in [220, 320, 419]:
        p.session(token, touch=True)
    now = 420
    with pytest.raises(PermissionError):
        p.session(token)


def client(p, log, visible=lambda _: True):
    app = Adapter(
        visible=visible,
        pilot=p,
        operation=lambda _: Operation("edit", "item", 1, "alex", "web"),
        allowed=lambda *_: True,
        commit=log.append,
    )
    return httpx.Client(
        transport=httpx.WSGITransport(app=app),
        base_url=p.origin,
        headers={
            "Origin": p.origin,
            "Content-Type": "application/json",
            "X-Cortex-Request": "1",
        },
    )


def test_http(pilot):
    log = []
    phone, handle = provision(pilot)
    with client(pilot, log) as c:
        for headers in [
            {"Origin": "https://evil.test"},
            {"X-Cortex-Request": ""},
            {"Content-Type": "text/plain"},
            {"Host": "evil.test"},
        ]:
            assert c.post("/login/options", json={}, headers=headers).status_code == 403
        assert c.get("/login/options").status_code == 403
        options = c.post("/login/options", json={})
        assert options.status_code == 200
        result = c.post("/login", content=sign(phone, options.text, handle))
        assert result.status_code == 200
        cookie = result.headers.get_list("set-cookie")[-1]
        assert all(
            x in cookie
            for x in [
                "__Host-session=",
                "Secure",
                "HttpOnly",
                "SameSite=Strict",
                "Path=/",
            ]
        )
        assert "Domain=" not in cookie
        assert c.post("/status", json={}).json()["reference"]
        options = c.post("/confirm/options", json={})
        proof = phone.reply(options.text, count=0)

        def submit(_):
            return c.post("/confirm", content=proof).status_code

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(submit, range(2))) == [200, 403]
        assert len(log) == 1
        assert c.post("/logout", json={}).status_code == 200
        assert c.post("/status", json={}).status_code == 403


@pytest.mark.parametrize("reason", ["version", "denied", "logout"])
def test_changed_during_confirmation(pilot, reason):
    phone, handle = provision(pilot)
    token = login(pilot, phone, handle)
    op = Operation("edit", "item", 1, "alex", "web")
    proof = phone.reply(pilot.begin(token, op), count=0)
    if reason == "version":
        op = Operation("edit", "item", 2, "alex", "web")

    def allowed(*_):
        if reason == "logout":
            pilot.logout(token)
        return reason != "denied"

    with pytest.raises(PermissionError):
        pilot.execute(token, op, proof, allowed, lambda _: pytest.fail())


def test_page_and_queue_after_permission_loss(pilot):
    phone, handle = provision(pilot)
    granted = True
    with client(pilot, [], lambda _: granted) as c:
        options = c.post("/login/options", json={})
        c.post("/login", content=sign(phone, options.text, handle))
        token = c.cookies["__Host-session"]
        assert c.post("/status", json={}).status_code == 200
        op = Operation("view", "item", 1, "alex", "web")
        output = []

        def job():
            pilot.deliver(token, op, lambda *_: granted, lambda: output.append(1))

        job()
        granted = False
        assert c.post("/status", json={}).status_code == 403
        with pytest.raises(PermissionError):
            job()
        granted = True
        pilot.logout(token)
        with pytest.raises(PermissionError):
            job()
        assert output == [1]


def test_admin_retry_and_total_loss(pilot):
    options = pilot.bootstrap("alex")
    with pytest.raises(PermissionError):
        pilot.enroll("alex", Authenticator().reply(options, flags=1))
    phone, _ = provision(pilot)
    pilot.remove("alex", phone.identifier)
    with pytest.raises(PermissionError):
        pilot.bootstrap("alex")


def test_http_backup_and_recovery(pilot):
    phone, handle = provision(pilot)
    backup = Authenticator()
    with client(pilot, []) as c:

        def submit(action, device):
            options = c.post("/" + action + "/options", json={})
            return c.post("/" + action, content=sign(device, options.text, handle))

        assert submit("login", phone).status_code == 200
        registration = submit("add", phone)
        assert (
            c.post(
                "/enroll", content=backup.reply(registration.text, count=0)
            ).status_code
            == 200
        )
        assert submit("login", backup).status_code == 200
        assert submit("recover", backup).status_code == 200
        assert c.post("/status", json={}).status_code == 403
        assert submit("login", phone).status_code == 403
        assert submit("login", backup).status_code == 200
