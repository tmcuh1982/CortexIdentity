"""Native macOS probes for the trusted deployment."""

import plistlib
import subprocess
from base64 import b64decode
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest
from tempfile import gettempdir

from cortexidentity.passkeys import MacKeychain

from .production import PrivacyControls


def _mount(path: Path) -> Path:
    if path.is_symlink() or not path.is_absolute():
        raise PermissionError
    current = (
        path.resolve(strict=True) if path.exists() else path.parent.resolve(strict=True)
    )
    device = current.stat().st_dev
    data = Path("/System/Volumes/Data")
    if data.stat().st_dev == device:
        return data
    while current.parent != current and current.parent.stat().st_dev == device:
        current = current.parent
    return current


def _protected(mount: Path) -> bool:
    result = subprocess.run(
        ["/usr/sbin/diskutil", "info", "-plist", str(mount)],
        capture_output=True,
        check=True,
        timeout=5,
    )
    info = plistlib.loads(result.stdout)
    return (
        info.get("MountPoint") == str(mount)
        and info.get("FileVault") is True
        and info.get("Encryption") is True
        and info.get("Locked") is False
    )


def mac_controls(
    controls: PrivacyControls, *, files: tuple[Path, ...], keys: Mapping[str, bytes]
) -> PrivacyControls:
    """Pin configured paths and compare each native Keychain entry to its active key."""
    if (
        not files
        or not {"memory", "journal", "archives"} <= keys.keys()
        or any(not name or len(key) != 32 for name, key in keys.items())
    ):
        raise PermissionError
    if len(set(keys.values())) != len(keys):
        raise PermissionError
    pinned = {path: path.resolve() for path in files}
    devices = {path: _mount(path).stat().st_dev for path in files}
    expected = {name: sha256(key).digest() for name, key in keys.items()}

    def encrypted() -> bool:
        if any(path.resolve() != target for path, target in pinned.items()):
            return False
        if any(
            _mount(path).stat().st_dev != device for path, device in devices.items()
        ):
            return False
        mounts = {_mount(path) for path in (*files, Path(gettempdir()))}
        return all(_protected(mount) for mount in mounts)

    def available() -> bool:
        chain = MacKeychain()
        for account, digest in expected.items():
            value = chain.read("storage." + account)
            if not value or not compare_digest(
                sha256(b64decode(value, altchars=b"-_", validate=True)).digest(), digest
            ):
                return False
        return True

    return replace(
        controls,
        encrypted_volume=encrypted,
        keys_available=available,
        storage_paths=frozenset(pinned.values()),
    )
