import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from pydantic import ValidationError

from cortexidentity import ProvisionedAuthority, RegistrySnapshot

KEYS = {"ref-a": "fake-a", "ref-b": "fake-b"}


@pytest.fixture
def auth():
    service = ProvisionedAuthority(simulated_keys=KEYS)
    service.provision_device("a", "PL", "salon", "ref-a")
    service.provision_device("b", "BE", "bureau", "ref-b")
    service.register_person("demo")
    return service


def identify(auth, device="a"):
    return auth.verify(device, auth.start(device, key=f"fake-{device}"), "demo")


@pytest.mark.parametrize(
    "device,key",
    [("unknown", "fake-a"), ("a", None), ("a", "fake-b"), ("a", "é"), ("a", "")],
)
def test_no_fallback_and_no_unauthenticated_suspension(auth, device, key):
    token = identify(auth)
    with pytest.raises(PermissionError):
        auth.start(device, "BE", key=key)
    assert auth.resolve("a", token).person == "demo"


def test_site_discrepancy_and_move(auth):
    token = identify(auth)
    other = identify(auth, "b")
    with pytest.raises(PermissionError):
        auth.start("a", "BE", key="fake-a")
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
    with pytest.raises(PermissionError):
        auth.start("a", "PL", key="fake-a")
    suspended = auth.snapshot().devices[0]
    assert suspended.status == "suspended"
    assert suspended.timezone == "Europe/Warsaw"
    auth.confirm_site("a", "BE", "entrée")
    moved = auth.snapshot().devices[0]
    assert (moved.version, moved.room, moved.timezone) == (
        3,
        "entrée",
        "Europe/Brussels",
    )
    p = auth.resolve("a", auth.start("a", key="fake-a"))
    assert p.site == "BE" and not p.authenticated
    assert auth.resolve("b", other).person == "demo"


def test_move_invalidates_active_session(auth):
    token = identify(auth)
    auth.confirm_site("a", "BE", "salon")
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
    with pytest.raises(PermissionError):
        auth.interrupt("a")


def test_only_registered_active_person_can_be_verified(auth):
    token = auth.start("a", key="fake-a")
    with pytest.raises(PermissionError):
        auth.verify("a", token, "unknown")
    auth.revoke("demo")
    assert auth.resolve("a", auth.verify("a", token, "demo")).authenticated


def test_suspend_person_across_sites(auth):
    tokens = {device: identify(auth, device) for device in ("a", "b")}
    auth.suspend_person("demo")
    for device, token in tokens.items():
        with pytest.raises(PermissionError):
            auth.resolve(device, token)
    public = auth.start("a", key="fake-a")
    with pytest.raises(PermissionError):
        auth.register_person("demo")
    with pytest.raises(PermissionError):
        auth.verify("a", public, "demo")
    auth.resume_person("demo")
    assert auth.resolve("a", auth.verify("a", public, "demo")).authenticated


def test_device_suspension_and_terminal_revocation(auth):
    token = identify(auth)
    auth.suspend_device("a")
    with pytest.raises(PermissionError):
        auth.start("a", key="fake-a")
    auth.confirm_site("a", "PL", "salon")
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
    token = identify(auth)
    auth.revoke_device("a")
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
    with pytest.raises(PermissionError):
        auth.confirm_site("a", "PL", "salon")
    with pytest.raises(PermissionError):
        auth.provision_device("a", "PL", "salon", "ref-a")
    with pytest.raises(PermissionError):
        auth.provision_device("c", "PL", "salon", "ref-a")


def test_snapshot_roundtrip(auth):
    token = identify(auth)
    auth.revoke_device("b")
    auth.suspend_person("demo")
    public = auth.start("a", key="fake-a")
    data = auth.snapshot().model_dump_json()
    assert all(value not in data for value in [*KEYS.values(), token, public])
    snapshot = RegistrySnapshot.model_validate_json(data)
    restored = ProvisionedAuthority(simulated_keys=KEYS, snapshot=snapshot)
    with pytest.raises(PermissionError):
        restored.resolve("a", public)
    with pytest.raises(PermissionError):
        restored.start("b", key="fake-b")
    new = restored.start("a", key="fake-a")
    with pytest.raises(PermissionError):
        restored.verify("a", new, "demo")
    missing = ProvisionedAuthority(simulated_keys={}, snapshot=snapshot)
    with pytest.raises(PermissionError):
        missing.start("a", key="fake-a")


@pytest.mark.parametrize(
    "field", ["devices", "persons", "schema_version", "status", "key_ref", "extra"]
)
def test_invalid_snapshot(auth, field):
    data = auth.snapshot().model_dump(mode="json")
    if field in ("devices", "persons"):
        data[field].append(data[field][0])
    elif field == "status":
        del data["persons"][0]["status"]
    elif field == "key_ref":
        data["devices"][1]["key_ref"] = "ref-a"
    else:
        data[field] = 2
    with pytest.raises(ValidationError):
        RegistrySnapshot.model_validate_json(json.dumps(data))


@pytest.mark.parametrize("keys", [{"a": "", "b": "b"}, {"a": "same", "b": "same"}])
def test_invalid_simulated_keys(keys):
    with pytest.raises(ValueError):
        ProvisionedAuthority(simulated_keys=keys)


def test_invalid_provisioning(auth):
    with pytest.raises(PermissionError):
        auth.provision_device("c", "BE", "bureau", "missing")
    with pytest.raises(ValidationError):
        auth.confirm_site("a", "BE", " ")
    assert auth.snapshot().devices[0].site == "PL"


def test_suspension_serialized_with_identification(auth):
    public = auth.start("a", key="fake-a")
    ready = Barrier(2, timeout=5)

    def verify():
        ready.wait()
        try:
            return auth.verify("a", public, "demo")
        except PermissionError:
            return None

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(verify)
        ready.wait()
        auth.suspend_person("demo")
        token = future.result()
    if token is not None:
        with pytest.raises(PermissionError):
            auth.resolve("a", token)
    with pytest.raises(PermissionError):
        identify(auth)


def test_restore_revalidates_unchecked_copies(auth):
    snapshot = auth.snapshot()
    invalid = snapshot.model_copy(update={"devices": snapshot.devices * 2})
    with pytest.raises(ValidationError):
        ProvisionedAuthority(simulated_keys=KEYS, snapshot=invalid)
