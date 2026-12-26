"""Offline recovery for small deployments. Run with all writers stopped."""

import os
import struct
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_bytes
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4

from cortexmemory import Store
from cortexmemory.vault import Vault
from cortexmemory.witness import Witness
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from cortexidentity import RegistryStore

from .journal import Journal
from .production import PrivacyControls

_JOINT = b"CIJOINT2"
_LENGTH = struct.Struct(">Q")
_LABEL = b"CortexIdentity/paired/v1"
_HEADER = struct.Struct(">QQ")
_DAY = timedelta(days=1)


class RecoveryError(RuntimeError):
    """No service may be opened from an unsuccessful recovery."""


def _volume(path: Path) -> int:
    return path.stat().st_dev


def require_separation(active: Path, witness: Path, archives: Path) -> None:
    if (
        not archives.is_dir()
        or not witness.is_file()
        or len({_volume(active), _volume(witness), _volume(archives)}) != 3
    ):
        raise RecoveryError


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise RecoveryError
    return value.astimezone(UTC)


def _publish(path: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)


@dataclass(frozen=True, slots=True)
class Recovered:
    directory: Path
    snapshot_age: timedelta
    elapsed: timedelta


class Archives:
    """One dedicated directory and one independent 256-bit key per installation."""

    def __init__(
        self, directory: Path, key: bytes, *, privacy: PrivacyControls
    ) -> None:
        if not isinstance(key, bytes) or len(key) != 32 or not directory.is_dir():
            raise RecoveryError
        self._privacy = privacy
        self._root = directory.resolve()
        self._cipher = AESGCM(key)

    def save(
        self, identity: RegistryStore, memory: Store, *, journal: Journal | None
    ) -> Path:
        self._privacy.require_storage(
            self._root,
            identity.recovery_paths()[0],
            *([journal.path] if journal else []),
        )
        self._privacy.require_store_paths(memory)
        require_separation(*identity.recovery_paths(), self._root)
        now = int(datetime.now(UTC).timestamp())
        path = self._root / f"{uuid4().hex}.ciarchive"
        with TemporaryDirectory(dir=self._root) as tmp:
            archive = Path(tmp) / "memory.cmbackup"
            memory.backup(archive)
            image = identity.snapshot_bytes()
            data = _HEADER.pack(now, len(image)) + image + archive.read_bytes()
            if journal is not None:
                payload = journal.snapshot_bytes()
                data = _JOINT + _LENGTH.pack(len(payload)) + payload + data
            nonce = token_bytes(12)
            _publish(
                path,
                nonce + self._cipher.encrypt(nonce, data, _LABEL + path.name.encode()),
            )
        return path

    def _read(self, path: Path) -> tuple[datetime, bytes, bytes, bytes | None]:
        if (
            path.parent.resolve() != self._root
            or path.suffix != ".ciarchive"
            or path.is_symlink()
            or not path.is_file()
        ):
            raise RecoveryError
        raw = path.read_bytes()
        try:
            data = self._cipher.decrypt(raw[:12], raw[12:], _LABEL + path.name.encode())
            journal = None
            if data.startswith(_JOINT):
                (length,) = _LENGTH.unpack_from(data, len(_JOINT))
                start = len(_JOINT) + _LENGTH.size
                if not length or start + length >= len(data):
                    raise RecoveryError
                journal = data[start : start + length]
                data = data[start + length :]
            stamp, size = _HEADER.unpack_from(data)
            end = _HEADER.size + size
            if not size or end >= len(data):
                raise RecoveryError
            return (
                datetime.fromtimestamp(stamp, UTC),
                data[_HEADER.size : end],
                data[end:],
                journal,
            )
        except Exception:  # noqa: BLE001 - never disclose archive details
            raise RecoveryError from None

    def rotate(self) -> int:
        """Only authenticated archives of this installation. Ignore file mtimes."""
        now = datetime.now(UTC)
        self._privacy.require_storage(self._root)
        expired = []
        for path in self._root.glob("*.ciarchive"):
            created, _, _, _ = self._read(path)
            if created > now:
                raise RecoveryError
            if now - created >= 30 * _DAY:
                expired.append(path)
        for path in expired:
            path.unlink()
        return len(expired)

    def recover(
        self,
        path: Path,
        *,
        parent: Path,
        witness: Path,
        vault: Vault,
        incident: datetime,
        journal: tuple[bytes, Witness] | None,
        validate: Callable[..., bool],
        purge_derivatives: Callable[[], bool],
    ) -> Recovered:
        """Restore into new private staging only. No overwrite or automatic cutover."""
        self._privacy.require_storage(self._root, parent, vault.path)
        require_separation(parent, witness, self._root)
        incident = _utc(incident)
        created, image, memory, payload = self._read(path)
        if (journal is None) != (payload is None):
            raise RecoveryError
        age = incident - created
        delay = datetime.now(UTC) - incident
        if not timedelta() <= age <= _DAY or not timedelta() <= delay < timedelta(
            hours=4
        ):
            raise RecoveryError
        with TemporaryDirectory(dir=parent) as tmp:
            work = Path(tmp)
            stage = parent / f"quarantine-{uuid4().hex}"
            stage.mkdir(mode=0o700)
            _publish(work / "identity.db", image)
            _publish(work / "memory.cmbackup", memory)
            try:
                business = None
                if journal is not None and payload is not None:
                    destination = stage / "journal"
                    _publish(destination, payload)
                    business = Journal(destination, *journal)
                with RegistryStore(work / "identity.db", witness):
                    pass
                (work / "identity.db").rename(stage / "identity.db")
                with RegistryStore(stage / "identity.db", witness) as identity:
                    vault.restore(work / "memory.cmbackup", stage / "memory.db")
                    with Store(stage / "memory.db", vault=vault) as store:
                        if purge_derivatives() is not True:
                            raise RecoveryError
                        try:
                            valid = (
                                validate(identity, store)
                                if business is None
                                else validate(identity, store, business)
                            )
                            if business is not None:
                                business.check()
                            if valid is not True:
                                raise RecoveryError
                            if identity.has_pending_revocations():
                                raise RecoveryError
                        finally:
                            if purge_derivatives() is not True:
                                raise RecoveryError
            except Exception:  # noqa: BLE001 - keep advanced state in quarantine
                if not any(stage.iterdir()):
                    stage.rmdir()
                raise RecoveryError from None
            elapsed = datetime.now(UTC) - incident
            if not timedelta() <= elapsed < timedelta(hours=4):
                raise RecoveryError
            target = parent / f"recovered-{uuid4().hex}"
            stage.rename(target)
        return Recovered(target, age, elapsed)


def maintenance(
    *,
    last_backup: datetime,
    last_drill: datetime,
    backup: Callable[[], bool],
    drill: Callable[[], bool],
    rotate: Callable[[], int],
) -> None:
    """Called by the trusted scheduler. Record success externally, never on failure."""
    now = datetime.now(UTC)
    age = now - _utc(last_backup)
    since = now - _utc(last_drill)
    if min(age, since) < timedelta():
        raise RecoveryError
    if age >= _DAY and backup() is not True:
        raise RecoveryError
    if since >= 90 * _DAY and drill() is not True:
        raise RecoveryError
    rotate()
