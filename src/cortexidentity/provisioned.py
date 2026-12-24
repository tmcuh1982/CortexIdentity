"""Provisioned authority for a trusted host using synthetic device keys."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from secrets import compare_digest
from threading import Lock
from time import monotonic
from typing import Literal

from .authority import Authority
from .models import Principal, Site
from .registry import Device, Person, RegistrySnapshot
from .revocation import (
    Invalidation,
    PolicyTarget,
    RevocationPending,
    Revocations,
    RevocationTarget,
)
from .storage import RegistryStore, StorageError


class ProvisionedAuthority(Authority):
    """Start empty unless a trusted snapshot is supplied. No legacy fallback."""

    def __init__(
        self,
        *,
        simulated_keys: Mapping[str, str],
        snapshot: RegistrySnapshot | None = None,
        store: RegistryStore | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        super().__init__(clock)
        self._keys = dict(simulated_keys)
        if any(
            not isinstance(k, str) or not k or not k.isascii()
            for k in self._keys.values()
        ) or len(set(self._keys.values())) != len(self._keys):
            raise ValueError("Expected distinct nonempty ASCII simulation keys")
        self._devices: dict[str, Device] = {}
        self._persons: dict[str, Person] = {}
        self._store = store
        self._retired: set[str] = set()
        self._failed = False
        self._revocations = Revocations()
        self._targets: dict[str, RevocationTarget] = {}
        self._policy: PolicyTarget | None = None
        self._dispatch = Lock()
        if store is not None:
            if snapshot is not None:
                raise ValueError("A persistent authority loads only its store")
            snapshot, self._retired, self._revocations = store._claim()
        self._recovering = bool(self._revocations.pending)
        if snapshot is not None:
            snapshot = RegistrySnapshot.model_validate(snapshot)
            self._devices = {d.device: d for d in snapshot.devices}
            self._persons = {p.person: p for p in snapshot.persons}

    @contextmanager
    def _decision(self, operation: str, device: str | None) -> Iterator[None]:
        with self._lock:
            if self._failed:
                raise StorageError("Authority unavailable")
            if (
                self._recovering or (self._revocations.targets and self._policy is None)
            ) and operation not in (
                "bind_revocations",
                "ack_revocation",
                "revoke_device",
                "suspend_person",
                "revoke",
                "end",
            ):
                raise RevocationPending
            allowed = False
            try:
                yield
                allowed = True
            finally:
                # A denied site mismatch can itself suspend a device.
                if self._store is not None:
                    try:
                        known = device if device in self._devices else None
                        self._store._record(
                            operation,
                            known,
                            allowed,
                            self._snapshot(),
                            self._retired,
                            self._revocations,
                        )
                    except Exception:
                        self._failed = True
                        for name in list(self._sessions):
                            self._drop(name)
                        raise

    def bind_revocations(
        self,
        memory: RevocationTarget,
        policy: PolicyTarget,
        *,
        extra: Mapping[str, RevocationTarget] | None = None,
    ) -> None:
        """Attach the same host services before serving, then retry interrupted work."""
        targets = dict(extra or {})
        if {"memory", "policy", "passkeys"} & targets.keys():
            raise ValueError("Reserved target name")
        targets["memory"] = memory
        if not callable(getattr(policy, "revoke", None)) or any(
            not callable(getattr(target, method, None))
            for target in targets.values()
            for method in ("revoke_device", "revoke_person")
        ):
            raise TypeError("Incomplete revocation target")
        names = ("memory", *sorted(set(targets) - {"memory"}))
        with self._decision("bind_revocations", None):
            if self._policy is not None:
                if self._policy is not policy or self._targets["memory"] is not memory:
                    raise PermissionError
                if extra is not None and (
                    names != self._revocations.targets
                    or any(self._targets[k] is not v for k, v in targets.items())
                ):
                    raise PermissionError
            else:
                if self._revocations.targets and names != self._revocations.targets:
                    raise RevocationPending
                self._revocations = Revocations(
                    targets=names, pending=self._revocations.pending
                )
                self._targets = targets
                self._policy = policy
        self.retry_revocations()

    @property
    def pending_revocations(self) -> tuple[Invalidation, ...]:
        with self._lock:
            if self._failed:
                raise StorageError("Authority unavailable")
            return self._revocations.pending

    def _enqueue(
        self, scope: Literal["device", "person"], subject: str, *, passkey: bool = False
    ) -> None:
        names = self._revocations.targets
        if names and scope == "person":
            names = (*names, "policy")
        if passkey:
            names = (*names, "passkeys")
        if not names:
            return
        pending = list(self._revocations.pending)
        for name in names:
            item = Invalidation(scope=scope, subject=subject, target=name)
            if item not in pending:
                pending.append(item)
        self._revocations = Revocations(
            targets=self._revocations.targets, pending=tuple(pending)
        )

    def _deliver(self, item: Invalidation) -> object:
        if self._policy is None:
            raise RevocationPending
        if item.target == "policy":
            return self._policy.revoke(item.subject)
        elif item.scope == "device":
            return self._targets[item.target].revoke_device(item.subject)
        else:
            return self._targets[item.target].revoke_person(item.subject)

    def retry_revocations(self) -> None:
        """Never hold the identity lock during a call into another component."""
        if not self._dispatch.acquire(blocking=False):
            raise RevocationPending
        try:
            for item in self.pending_revocations:
                try:
                    confirmed = self._deliver(item) is None
                except Exception:  # noqa: BLE001 - do not expose service errors
                    confirmed = False
                if not confirmed:
                    continue
                with self._decision("ack_revocation", None):
                    remaining = tuple(p for p in self._revocations.pending if p != item)
                    self._revocations = Revocations(
                        targets=self._revocations.targets, pending=remaining
                    )
            with self._lock:
                if self._revocations.pending:
                    raise RevocationPending
                self._recovering = False
        finally:
            self._dispatch.release()

    def snapshot(self) -> RegistrySnapshot:
        with self._lock:
            if self._failed:
                raise StorageError("Authority unavailable")
            return self._snapshot()

    def _snapshot(self) -> RegistrySnapshot:
        return RegistrySnapshot(
            schema_version=1,
            devices=tuple(self._devices.values()),
            persons=tuple(self._persons.values()),
        )

    def _has_key(self, key_ref: str) -> bool:
        return key_ref in self._keys

    def provision_device(
        self, device: str, site: Site, room: str, key_ref: str
    ) -> None:
        record = Device(
            device=device,
            site=site,
            room=room,
            key_ref=key_ref,
            status="active",
            version=1,
        )
        with self._decision("provision_device", device):
            if (
                device in self._devices
                or key_ref in self._retired
                or not self._has_key(key_ref)
                or any(d.key_ref == key_ref for d in self._devices.values())
            ):
                raise PermissionError
            self._devices[device] = record

    def register_person(self, person: str) -> None:
        record = Person(person=person, status="active")
        with self._decision("register_person", None):
            if person in self._persons:
                raise PermissionError
            self._persons[person] = record

    def _require_clear(self, person: str) -> None:
        if any(
            p.scope == "person" and p.subject == person
            for p in self._revocations.pending
        ):
            raise RevocationPending

    def _check_person(self, person: str) -> None:
        self._require_clear(person)
        record = self._persons.get(person)
        if record is None or record.status != "active":
            raise PermissionError

    def revoke(self, person: str) -> None:
        """End sessions and withdraw grants when bound, without suspending the account."""
        with self._decision("revoke", None):
            if self._revocations.targets and person not in self._persons:
                raise PermissionError
            self._revoke_sessions(person)
            self._enqueue("person", person)
        self.retry_revocations()

    def suspend_person(self, person: str) -> None:
        self._suspend_person(person, passkey=False)

    def _suspend_person(self, person: str, *, passkey: bool) -> None:
        with self._decision("suspend_person", None):
            if person not in self._persons:
                raise PermissionError
            self._persons[person] = Person(person=person, status="suspended")
            self._revoke_sessions(person)
            self._enqueue("person", person, passkey=passkey)
        self.retry_revocations()

    def resume_person(self, person: str) -> None:
        with self._decision("resume_person", None):
            self._require_clear(person)
            if person not in self._persons:
                raise PermissionError
            self._persons[person] = Person(person=person, status="active")

    def _device(self, device: str) -> Device:
        record = self._devices.get(device)
        if record is None or record.status == "revoked":
            raise PermissionError
        return record

    def _replace(self, record: Device) -> None:
        self._drop(record.device)
        self._devices[record.device] = record

    def _suspend(self, record: Device) -> None:
        self._replace(
            record.model_copy(
                update={"status": "suspended", "version": record.version + 1}
            )
        )

    def suspend_device(self, device: str) -> None:
        with self._decision("suspend_device", device):
            self._suspend(self._device(device))

    def revoke_device(self, device: str) -> None:
        with self._decision("revoke_device", device):
            record = self._device(device)
            self._replace(
                record.model_copy(
                    update={"status": "revoked", "version": record.version + 1}
                )
            )
            self._enqueue("device", device)
        self.retry_revocations()

    def rotate_key(self, device: str, key_ref: str) -> None:
        """Switch to a preloaded reference, preserving suspension and retiring the old reference."""
        with self._decision("rotate_key", device):
            record = self._device(device)
            if (
                not self._has_key(key_ref)
                or key_ref in self._retired
                or any(d.key_ref == key_ref for d in self._devices.values())
            ):
                raise PermissionError
            updated = Device.model_validate(
                {
                    **record.model_dump(),
                    "key_ref": key_ref,
                    "version": record.version + 1,
                }
            )
            self._retired.add(record.key_ref)
            self._replace(updated)

    def confirm_site(self, device: str, site: Site, room: str) -> None:
        """Administrative confirmation, including after relocation."""
        with self._decision("confirm_site", device):
            record = self._device(device)
            self._replace(
                Device(
                    device=device,
                    site=site,
                    room=room,
                    key_ref=record.key_ref,
                    status="active",
                    version=record.version + 1,
                )
            )

    def start(
        self, device: str, site: Site | None = None, *, key: str | None = None
    ) -> str:
        """Authenticate before acting on an optional site discrepancy."""
        with self._decision("start", device):
            record = self._device(device)
            expected = self._keys.get(record.key_ref)
            if (
                record.status != "active"
                or expected is None
                or not isinstance(key, str)
                or not key.isascii()
                or not compare_digest(expected, key)
            ):
                raise PermissionError
            if site is not None and site != record.site:
                self._suspend(record)
                raise PermissionError
            return self._issue(Principal(device=device, site=record.site), self._now())
