from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from pydantic import ValidationError

from cortexidentity import Operation, PhoneAuthority, SimulatedPhone

OP = Operation(action="read", resource="event_1", recipient="demo", channel="phone")


@pytest.fixture
def now():
    return [0]


@pytest.fixture
def phone():
    return SimulatedPhone("demo")


@pytest.fixture
def auth(phone, now):
    service = PhoneAuthority(
        provider=phone,
        simulated_keys={"ka": "fake-a", "kb": "fake-b"},
        clock=lambda: now[0],
    )
    service.provision_device("a", "PL", "salon", "ka")
    service.provision_device("b", "BE", "bureau", "kb")
    service.register_person("demo")
    service.register_person("other")
    return service


def exchange(auth, phone, token, request):
    return auth.exchange(request.device, token, request.code, phone.approve(request))


def login(auth, phone, device="a"):
    public = auth.start(device, key=f"fake-{device}")
    request = auth.begin_pairing(device, public, "demo")
    return auth.finish_pairing(device, public, exchange(auth, phone, public, request))


@pytest.fixture
def confirmed(auth, phone):
    token = login(auth, phone)
    return token, exchange(auth, phone, token, auth.begin_confirmation("a", token, OP))


def test_pairing_requires_explicit_approval(auth, phone):
    token = auth.start("a", key="fake-a")
    with pytest.raises(PermissionError):
        auth.verify("a", token, "demo")
    with pytest.raises(PermissionError):
        auth.begin_confirmation("a", token, OP)
    with pytest.raises(PermissionError):
        auth.begin_pairing("a", token, "unknown")
    with pytest.raises(PermissionError):
        phone.approve(auth.begin_pairing("a", token, "other"))
    request = auth.begin_pairing("a", token, "demo")
    with pytest.raises(PermissionError):
        auth.exchange("a", token, request.code, "yes")
    response = phone.approve(request)
    with pytest.raises(PermissionError):
        auth.exchange("a", token, "invalid", response)
    proof = auth.exchange("a", token, request.code, response)
    with pytest.raises(PermissionError):
        auth.exchange("a", token, request.code, response)
    with pytest.raises(PermissionError):
        auth.consume_confirmation("a", token, proof, OP)
    assert not auth.resolve("a", token).authenticated
    private = auth.finish_pairing("a", token, proof)
    assert auth.resolve("a", private).person == "demo"
    with pytest.raises(PermissionError):
        auth.finish_pairing("a", token, proof)
    with pytest.raises(PermissionError):
        auth.begin_pairing("a", private, "demo")
    snapshot = auth.snapshot().model_dump_json()
    for secret in (token, request.code, response, proof, private):
        assert secret not in snapshot
        assert secret not in repr(request)


def test_t05_cross_device_and_replay(auth, phone, confirmed):
    token, proof = confirmed
    other = login(auth, phone, "b")
    second = exchange(auth, phone, other, auth.begin_confirmation("b", other, OP))
    with pytest.raises(PermissionError):
        auth.consume_confirmation("b", other, proof, OP)
    with pytest.raises(PermissionError):
        auth.finish_pairing("a", token, proof)
    auth.consume_confirmation("a", token, proof, OP)
    with pytest.raises(PermissionError):
        auth.consume_confirmation("a", token, proof, OP)
    with pytest.raises(PermissionError):
        auth.consume_confirmation("b", other, proof, OP)
    auth.consume_confirmation("b", other, second, OP)


@pytest.mark.parametrize("field", ["action", "resource", "recipient"])
def test_operation_binding(auth, confirmed, field):
    token, proof = confirmed
    with pytest.raises(PermissionError):
        auth.consume_confirmation(
            "a", token, proof, OP.model_copy(update={field: "other"})
        )
    auth.consume_confirmation("a", token, proof, OP)


def test_phone_only(auth, confirmed):
    token, proof = confirmed
    with pytest.raises(ValidationError):
        auth.consume_confirmation(
            "a", token, proof, OP.model_copy(update={"channel": "voice"})
        )


@pytest.mark.parametrize("when", ["code", "proof", "confirmation", "session"])
def test_deadlines(auth, phone, now, when):
    public = auth.start("a", key="fake-a")
    request = auth.begin_pairing("a", public, "demo")
    if when == "code":
        now[0] = 60
        with pytest.raises(PermissionError):
            exchange(auth, phone, public, request)
        return
    now[0] = 59
    proof = exchange(auth, phone, public, request)
    if when == "proof":
        now[0] = 60
        with pytest.raises(PermissionError):
            auth.finish_pairing("a", public, proof)
        return
    token = auth.finish_pairing("a", public, proof)
    if when == "session":
        now[0] = 350
    request = auth.begin_confirmation("a", token, OP)
    proof = exchange(auth, phone, token, request)
    now[0] = 359 if when == "session" else 119
    with pytest.raises(PermissionError):
        auth.consume_confirmation("a", token, proof, OP)


@pytest.mark.parametrize("suspend", [False, True])
def test_cancel_pending_public_pairing(auth, phone, suspend):
    public = auth.start("a", key="fake-a")
    proof = exchange(auth, phone, public, auth.begin_pairing("a", public, "demo"))
    if suspend:
        auth.suspend_person("demo")
        auth.resume_person("demo")
    else:
        auth.revoke("demo")
    with pytest.raises(PermissionError):
        auth.finish_pairing("a", public, proof)


@pytest.mark.parametrize(
    "event",
    [
        "interrupt",
        "end",
        "revoke_device",
        "suspend_device",
        "revoke",
        "suspend_person",
        "move",
        "restart",
    ],
)
def test_cancel_confirmation(auth, confirmed, event):
    token, proof = confirmed
    if event == "move":
        auth.confirm_site("a", "BE", "salon")
    elif event == "restart":
        auth.start("a", key="fake-a")
    elif event in ("revoke", "suspend_person"):
        getattr(auth, event)("demo")
    else:
        getattr(auth, event)("a")
    with pytest.raises(PermissionError):
        auth.consume_confirmation("a", token, proof, OP)


def test_replacement_and_stale_response(auth, phone, confirmed):
    token, proof = confirmed
    first = auth.begin_confirmation("a", token, OP)
    response = phone.approve(first)
    second = auth.begin_confirmation("a", token, OP)
    with pytest.raises(PermissionError):
        auth.exchange("a", token, second.code, response)
    fresh = exchange(auth, phone, token, second)
    with pytest.raises(PermissionError):
        auth.consume_confirmation("a", token, proof, OP)
    auth.consume_confirmation("a", token, fresh, OP)


def test_revoke_during_provider_call(auth, phone, monkeypatch):
    public = auth.start("a", key="fake-a")
    request = auth.begin_pairing("a", public, "demo")

    def validate(request, response):
        auth.revoke("demo")
        return "demo"

    monkeypatch.setattr(phone, "validate", validate)
    with pytest.raises(PermissionError):
        exchange(auth, phone, public, request)


def test_wrong_provider_identity(auth, phone, monkeypatch):
    public = auth.start("a", key="fake-a")
    request = auth.begin_pairing("a", public, "demo")
    monkeypatch.setattr(phone, "validate", lambda *_: "other")
    with pytest.raises(PermissionError):
        exchange(auth, phone, public, request)


def test_atomic_consumption(auth, confirmed):
    token, proof = confirmed
    ready = Barrier(2, timeout=5)

    def consume(_):
        ready.wait()
        try:
            auth.consume_confirmation("a", token, proof, OP)
        except PermissionError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(consume, range(2))) == 1


def test_preserve_original_deadline_after_late_pairing(auth, phone, now):
    public = auth.start("a", key="fake-a")
    now[0] = 290
    request = auth.begin_pairing("a", public, "demo")
    proof = exchange(auth, phone, public, request)
    token = auth.finish_pairing("a", public, proof, preserve_deadline=True)
    auth.end_if_current("a", public)
    assert auth.resolve("a", token).person == "demo"
    assert auth.session_deadline("a", token).utcoffset().total_seconds() == 0
    now[0] = 300
    with pytest.raises(PermissionError):
        auth.session_deadline("a", token)


def test_close_only_matching_credentials(auth, phone):
    token = login(auth, phone)
    auth.end_if_current("a", "invalid")
    assert auth.resolve("a", token).authenticated
    auth.end_if_current("a", token)
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
