import httpx
import pytest
from test_gateway import HOST, Authenticator
from test_web_pilot import sign

from web.cortexidentity_web.pilot import Pilot
from web.iphone import Trial, select

IP = "100.64.0.2"


def test_select():
    status = {
        "Self": {"DNSName": HOST + "."},
        "CertDomains": [HOST],
        "TailscaleIPs": ["100.64.0.1"],
        "Peer": {
            "a": {"Online": True, "OS": "iOS", "ID": "phone", "TailscaleIPs": [IP]}
        },
    }
    assert select(status, HOST, "phone") == ("100.64.0.1", [IP])
    for host, peer in [(HOST, "other"), ("other.test", "phone")]:
        with pytest.raises((ValueError, PermissionError)):
            select(status, host, peer)
    status["Peer"]["a"]["Online"] = False
    with pytest.raises((ValueError, PermissionError)):
        select(status, HOST, "phone")


def browser(app, ip=IP):
    return httpx.Client(
        transport=httpx.WSGITransport(app=app, remote_addr=ip),
        base_url=app.pilot.origin,
        headers={
            "Origin": app.pilot.origin,
            "X-Cortex-Request": "1",
            "Content-Type": "application/json",
        },
    )


def test_refuse_untrusted_peer():
    def unavailable(_):
        raise OSError

    for peer in [lambda ip: ip == IP, unavailable]:
        app = Trial(Pilot(HOST), peer, initial=True)
        with browser(app, "100.64.0.3") as c:
            assert c.get("/", headers={"X-Forwarded-For": IP}).status_code == 403
            assert c.post("/initial/options", json={}).status_code == 403


def test_private_trial(monkeypatch):
    monkeypatch.setattr("web.iphone.Timer.start", lambda _: None)
    phone = Authenticator()
    app = Trial(Pilot(HOST), lambda ip: ip == IP, initial=True)
    with browser(app) as c:
        for path in ["/", "/iphone.mjs", "/client.mjs"]:
            assert c.get(path).headers["cache-control"] == "no-store"
        assert c.post("/view", json={}).status_code == 403
        registration = c.post("/initial/options", json={})
        assert c.post("/initial/options", json={}).status_code == 403
        assert (
            c.post(
                "/initial", content=phone.reply(registration.text, count=0)
            ).status_code
            == 200
        )
        options = c.post("/login/options", json={})
        proof = sign(phone, options.text, registration.json()["user"]["id"])
        assert c.post("/login", content=proof).status_code == 200
        view = c.post("/view", json={}).json()
        assert c.post("/status", json={}).json()["reference"] == view["reference"]
        assert c.post("/masked", json=view["receipt"]).status_code == 403
        app.interrupt(c.cookies["__Host-session"])
        for path in ["/view", "/status", "/confirm/options"]:
            assert c.post(path, json={}).status_code == 403
        assert c.post("/masked", json="wrong").status_code == 403
        result = c.post("/masked", json=view["receipt"]).json()
        assert result["ack"] >= result["server"] >= 0
        assert c.post("/masked", json=view["receipt"]).status_code == 403


def test_private_port():
    p = Pilot(HOST, port=9443)
    app = Trial(p, lambda ip: ip == IP, initial=True)
    phone = Authenticator()
    with browser(app) as c:
        assert c.get("/", headers={"Host": HOST}).status_code == 403
        assert (
            c.post(
                "/initial/options", json={}, headers={"Origin": "https://" + HOST}
            ).status_code
            == 403
        )
        options = c.post("/initial/options", json={})
        assert options.json()["rp"]["id"] == HOST
        assert (
            c.post(
                "/initial", content=phone.reply(options.text, origin=p.origin, count=0)
            ).status_code
            == 200
        )
        for origin, expected in [("https://" + HOST, 403), (p.origin, 200)]:
            challenge = c.post("/login/options", json={})
            proof = sign(
                phone, challenge.text, options.json()["user"]["id"], origin=origin
            )
            assert c.post("/login", content=proof).status_code == expected


def test_enrollment_clock_starts_on_request():
    now = 0
    app = Trial(Pilot(HOST, lambda: now), lambda ip: ip == IP, initial=True)
    with browser(app) as c:
        now = 90
        options = c.post("/initial/options", json={})
        now = 100
        assert (
            c.post(
                "/initial", content=Authenticator().reply(options.text, count=0)
            ).status_code
            == 200
        )
