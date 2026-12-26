"""Small single-writer companion state. No conversations or session credentials."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from uuid import UUID

from cortexmemory import Conflict, Unavailable
from cortexmemory.witness import Witness
from cortexreachy.personality import JARVIS, Personality, Preferences
from cryptography.fernet import Fernet, InvalidToken
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from cortexidentity import Name, Site

ListScope = Literal["home_list", "shared_list"]


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class Change(Record):
    operation: UUID
    item: UUID
    scope: ListScope
    expected: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=256, pattern=r"\S", repr=False)


class Entry(Record):
    item: UUID
    scope: ListScope
    origin: Site
    version: int
    updated: AwareDatetime
    text: str = Field(repr=False)


class Receipt(Record):
    operation: UUID
    cursor: int
    status: Literal["applied", "expired", "conflict"]
    version: int | None = None


class Settings(Record):
    language: Literal["fr", "pl", "nl", "en", "de"] = "fr"
    preferences: Preferences = Preferences()
    version: int = 0


class Reminder(Record):
    person: Name
    site: Site
    instant: AwareDatetime
    timezone: str
    text: str = Field(repr=False)


class Pending(Record):
    change: Change
    device: Name
    site: Site
    person: Name
    created: AwareDatetime
    user_epoch: int
    device_epoch: int


class _State(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    schema_version: Literal[1] = 1
    entries: dict[UUID, Entry] = {}
    receipts: dict[UUID, tuple[str, Receipt]] = {}
    cursors: dict[str, int] = {}
    reminders: dict[UUID, Reminder] = {}
    scheduled: dict[UUID, str] = {}
    settings: dict[Name, Settings] = {}
    user_epochs: dict[Name, int] = {}
    device_epochs: dict[Name, int] = {}
    profiles: dict[str, Personality] = {JARVIS.version: JARVIS}
    active: str = JARVIS.version
    queue_key: str = Field(
        default_factory=lambda: Fernet.generate_key().decode(), repr=False
    )


class Journal:
    """Encrypted, independently witnessed state for the trusted host only."""

    def __init__(
        self,
        path: Path,
        key: bytes,
        witness: Witness,
        *,
        create: bool = False,
        deferred: bool = False,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._path = path
        self._cipher = Fernet(key)
        self._witness = witness
        self.deferred = deferred is True
        self._clock = clock
        if create:
            self._commit(None, _State())
        self._load()

    def now(self) -> datetime:
        current = self._clock()
        if current.utcoffset() is None:
            raise Unavailable
        return current.astimezone(UTC)

    def _pending(self, digest: bytes) -> Path:
        return self._path.with_name(f".{self._path.name}.{digest.hex()}.pending")

    def _sync_directory(self) -> None:
        fd = os.open(self._path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _load(self) -> tuple[bytes, _State]:
        try:
            if self._path.is_symlink():
                raise Unavailable
            digest = self._witness.read()
            try:
                data = self._path.read_bytes()
            except FileNotFoundError:
                data = b""
            if sha256(data).digest() == digest:
                return digest, _State.model_validate_json(self._cipher.decrypt(data))

            # Only finish the publication already selected by the witness.
            pending = self._pending(digest)
            if pending.is_symlink() or not pending.is_file():
                raise Unavailable
            data = pending.read_bytes()
            if sha256(data).digest() != digest:
                raise Unavailable
            state = _State.model_validate_json(self._cipher.decrypt(data))
            if self._witness.read() != digest:
                raise Unavailable
            os.replace(pending, self._path)
            self._sync_directory()
            return digest, state
        except (ValueError, OSError, InvalidToken):
            raise Unavailable from None

    @property
    def path(self) -> Path:
        return self._path

    def snapshot_bytes(self) -> bytes:
        digest, _ = self._load()
        payload = self._path.read_bytes()
        if sha256(payload).digest() != digest or self._witness.read() != digest:
            raise Unavailable
        return payload

    def check(self) -> None:
        self._load()

    def _commit(self, previous: bytes | None, state: _State) -> None:
        payload = self._cipher.encrypt(state.model_dump_json().encode())
        digest = sha256(payload).digest()
        pending = self._pending(digest)
        try:
            if previous is None and os.path.lexists(self._path):
                raise Unavailable
            with NamedTemporaryFile(dir=self._path.parent) as out:
                out.write(payload)
                out.flush()
                os.fsync(out.fileno())
                os.link(out.name, pending)
            self._sync_directory()
            # Even a failed advance may have written the new witness.
            self._witness.advance(previous, digest)
            if previous is None:
                os.link(pending, self._path)
                self._sync_directory()
                pending.unlink()
            else:
                os.replace(pending, self._path)
            self._sync_directory()
        except OSError:
            raise Unavailable from None

    @contextmanager
    def transaction(self) -> Iterator[_State]:
        digest, state = self._load()
        before = state.model_dump_json()
        yield state
        if state.model_dump_json() != before:
            self._commit(digest, state)

    def revoke_person(self, person: str) -> None:
        with self.transaction() as s:
            s.user_epochs[person] = s.user_epochs.get(person, 0) + 1
            s.settings.pop(person, None)
            s.reminders = {k: r for k, r in s.reminders.items() if r.person != person}

    def revoke_device(self, device: str) -> None:
        with self.transaction() as s:
            s.device_epochs[device] = s.device_epochs.get(device, 0) + 1

    def enqueue(self, pending: Pending) -> bytes:
        if not self.deferred:
            raise PermissionError
        with self.transaction() as s:
            return Fernet(s.queue_key.encode()).encrypt(
                pending.model_dump_json().encode()
            )

    def unpack(self, token: bytes) -> Pending:
        if not self.deferred or type(token) is not bytes or len(token) > 8192:
            raise PermissionError
        with self.transaction() as s:
            try:
                return Pending.model_validate_json(
                    Fernet(s.queue_key.encode()).decrypt(token)
                )
            except (InvalidToken, ValueError):
                raise PermissionError from None

    def apply(self, pending: Pending, *, deferred: bool) -> Receipt:
        change = pending.change
        with self.transaction() as s:
            if (
                s.device_epochs.get(pending.device, 0) != pending.device_epoch
                or s.user_epochs.get(pending.person, 0) != pending.user_epoch
            ):
                raise PermissionError
            fingerprint = sha256(
                pending.model_dump_json(exclude={"created"}).encode()
            ).hexdigest()
            previous = s.receipts.get(change.operation)
            if previous:
                if previous[0] != fingerprint:
                    raise Conflict
                return previous[1]
            now = self.now()
            old = s.entries.get(change.item)
            status = "applied"
            version = None
            if deferred and not timedelta() <= now - pending.created < timedelta(
                hours=24
            ):
                status = "expired"
            elif old is not None or change.expected != 0:
                # Policy grants append only. Never replace an existing row.
                if not deferred:
                    raise Conflict
                status = "conflict"
            else:
                version = change.expected + 1
                s.entries[change.item] = Entry(
                    item=change.item,
                    scope=change.scope,
                    origin=pending.site,
                    version=version,
                    updated=now,
                    text=change.text,
                )
            stream = f"{pending.person}:{pending.device}:{pending.site}"
            cursor = s.cursors.get(stream, 0) + 1
            s.cursors[stream] = cursor
            result = Receipt(
                operation=change.operation,
                cursor=cursor,
                status=status,
                version=version,
            )
            s.receipts[change.operation] = (fingerprint, result)
            return result
