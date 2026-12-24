import pytest

from cortexidentity import Authority


def test_rotate_revoke_and_expire():
    now = [0]
    auth = Authority(lambda: now[0])
    public = auth.start("a", "PL")
    token = auth.verify("a", public, "demo")
    assert auth.resolve("a", token).person == "demo"
    for device, key in [("a", public), ("b", token)]:
        with pytest.raises(PermissionError):
            auth.resolve(device, key)
    auth.revoke("demo")
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
    token = auth.start("a", "PL")
    now[0] = 300
    with pytest.raises(PermissionError):
        auth.resolve("a", token)
