"""Authenticated, single-threaded host operations. Never route a private event to speech."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from cortexmemory import Conflict, Unavailable
from cortexmemory.simulation import Deposit
from cortexreachy.personality import Preferences

from cortexidentity import Operation, Site
from cortexidentity.provenance import local_instant, zone

from .journal import (
    Change,
    Entry,
    Journal,
    ListScope,
    Pending,
    Receipt,
    Reminder,
    Settings,
)


@dataclass(frozen=True, slots=True, repr=False)
class Notice:
    id: UUID
    kind: str
    origin: Site
    text: str
    instant: datetime


@dataclass(frozen=True, slots=True, repr=False)
class Business:
    journal: Journal
    deliver: Callable[[str, Notice], bool]


class Workflows:
    """Bound to the original verified session, including after a new login."""

    def __init__(self, robot, phone, business: Business):
        self._robot = robot
        self._phone = phone
        self._business = business
        self._journal = business.journal
        self._guard = robot._task(lambda p: p.authenticated)
        self._person = self._guard.check().person

    def _live(self, *, write=False):
        p = self._guard.check()
        r = self._robot
        if r._gateway.pending_revocations:
            raise PermissionError
        access = r._memory._access(r._request)
        if (
            p.person != self._person
            or access.person != p.person
            or p.site not in access.homes
            or (write and not access.recording)
        ):
            raise PermissionError
        return p

    def _delivery(self, action, *, recipient=None, destination=None):
        p = self._live(write=action in ("send", "schedule"))
        if (
            self._robot._rules.allows_delivery(
                p,
                action,
                recipient=recipient if recipient is not None else p.person,
                destination=destination if destination is not None else p.site,
                channel="deposit" if action == "send" else "phone",
            )
            is not True
        ):
            raise PermissionError
        return p

    def _confirm(self, action, resource, perform):
        p = self._live()
        robot = self._robot
        phone = self._phone
        op = Operation(
            action=action, resource=resource, recipient=p.person, channel="phone"
        )

        def available():
            return phone.ready() is True and phone.available(p.person) is True

        if phone.authorize(p, op) is not True or not available():
            raise PermissionError
        self._live()
        task = robot._task(lambda current: current == p)
        challenge = robot._gateway.begin_confirmation(p.device, robot._token, op)
        proof = robot._approve(challenge, phone.approve)
        task.deliver_phone(
            op,
            proof,
            authorize=phone.authorize,
            available=available,
            deliver=lambda *_: perform(),
        )

    def _list(self, scope, *, write=False, origin=None):
        if scope not in ("home_list", "shared_list"):
            raise PermissionError
        p = self._live(write=write)
        if (
            self._robot._rules.allows(
                p, "create" if write else "read", scope, origin=origin or p.site
            )
            is not True
        ):
            raise PermissionError
        return p

    def items(self, scope: ListScope) -> tuple[Entry, ...]:
        p = self._list(scope)
        with self._journal.transaction() as s:
            rows = tuple(
                row
                for row in s.entries.values()
                if row.scope == scope
                and (scope == "shared_list" or row.origin == p.site)
            )
        for row in rows:
            self._list(scope, origin=row.origin)
        return rows

    def list_prompt(self, scope: ListScope, *, deferred: bool = False) -> str:
        p = self._list(scope, write=True)
        target = f"du foyer {p.site}" if scope == "home_list" else "commune PL et BE"
        if deferred:
            if not self._journal.deferred:
                raise PermissionError
            return f"Liste {target}. Garder cet ajout chiffré en attente pendant 24 h au maximum ?"
        return f"Confirmer cet ajout à la liste {target} ?"

    def _pending(self, change, confirmed):
        if confirmed is not True:
            raise PermissionError
        change = Change.model_validate(change)
        p = self._list(change.scope, write=True)
        with self._journal.transaction() as s:
            return Pending(
                change=change,
                device=p.device,
                site=p.site,
                person=p.person,
                created=self._journal.now(),
                user_epoch=s.user_epochs.get(p.person, 0),
                device_epoch=s.device_epochs.get(p.device, 0),
            )

    def apply(self, change: Change, *, confirmed: bool = False) -> Receipt:
        item = self._pending(change, confirmed)
        result = self._journal.apply(item, deferred=False)
        self._list(item.change.scope, write=True)
        return result

    def defer(
        self, change: Change, *, confirmed: bool = False, consent: bool = False
    ) -> bytes:
        if consent is not True:
            raise PermissionError
        return self._journal.enqueue(self._pending(change, confirmed))

    def sync(self, batch: tuple[bytes, ...]) -> tuple[Receipt, ...]:
        if not isinstance(batch, tuple) or not 1 <= len(batch) <= 20:
            raise ValueError
        self._live()
        results = []
        for token in batch:
            item = self._journal.unpack(token)
            p = self._list(item.change.scope, write=True)
            if (item.device, item.person, item.site) != (p.device, p.person, p.site):
                raise PermissionError
            try:
                results.append(self._journal.apply(item, deferred=True))
            except Conflict:
                # A reused operation id with different content cannot advance the cursor.
                results.append(
                    Receipt(
                        operation=item.change.operation, cursor=0, status="conflict"
                    )
                )
            self._list(item.change.scope, write=True)
        return tuple(results)

    def send(self, message: Deposit) -> UUID:
        if (
            not isinstance(message, Deposit)
            or self._robot._memory._store._vault is None
        ):
            raise PermissionError
        data = Deposit.model_validate(message.model_dump())
        if data.confirmed is not True:
            raise PermissionError
        self._delivery("send", recipient=data.recipient, destination=data.destination)
        key = self._robot._memory.send(self._robot._request, data)
        self._live()
        return key

    def _inbox(self, action):
        p = self._delivery(action)
        service = self._robot._memory
        rights = service._policies[p.person]
        sites = (
            rights.message_receive if action == "receive" else rights.message_receipt
        )
        if not rights.inbox or p.site not in sites or service._store._vault is None:
            raise PermissionError
        return p

    def _deliver(self, person, event):
        try:
            accepted = self._business.deliver(person, event)
        except Exception:  # noqa: BLE001 - discard private transport details
            accepted = False
        if accepted is not True:
            raise Unavailable

    def arrive(self) -> None:
        """One confirmed arrival permits at most one private delivery at this site."""
        p = self._inbox("receive")
        service = self._robot._memory

        def release():
            self._inbox("receive")
            with service._mail.transaction(service._store) as mail:
                item = mail.receive(p.person, p.site, self._journal.now())
                if item is not None:
                    event = Notice(
                        item.id, "message", item.origin, item.text, item.received
                    )
                    self._inbox("receive")
                    self._deliver(p.person, event)
                    self._inbox("receive")

        self._confirm("confirm_arrival", p.site, release)

    def receipt(self, key: UUID) -> bool:
        p = self._inbox("receipt")
        service = self._robot._memory
        with service._mail.transaction(service._store) as mail:
            result = mail.acknowledged(p.person, p.site, key, self._journal.now())
        self._inbox("receipt")
        return result

    def _reminder(self, action):
        p = self._delivery(action)
        policy = self._robot._memory._policies[p.person]
        sites = (
            policy.reminder_schedule if action == "schedule" else policy.reminder_claim
        )
        if p.site not in sites:
            raise PermissionError
        return p

    def schedule(self, key: UUID, local: datetime, text: str) -> None:
        p = self._reminder("schedule")
        if (
            not isinstance(key, UUID)
            or not isinstance(text, str)
            or not text.strip()
            or len(text) > 500
        ):
            raise ValueError
        reminder = Reminder(
            person=p.person,
            site=p.site,
            instant=local_instant(local, p.site),
            timezone=zone(p.site).key,
            text=text,
        )
        digest = sha256(key.bytes + reminder.model_dump_json().encode()).hexdigest()

        def save():
            self._reminder("schedule")
            with self._journal.transaction() as s:
                if key in s.scheduled:
                    if s.scheduled[key] != digest:
                        raise Conflict
                    return
                if reminder.instant <= self._journal.now():
                    raise ValueError
                s.scheduled[key] = digest
                s.reminders[key] = reminder

        self._confirm("schedule", digest, save)

    def claim(self, key: UUID) -> None:
        p = self._reminder("claim")

        def release():
            self._reminder("claim")
            with self._journal.transaction() as s:
                reminder = s.reminders.get(key)
                if (
                    not reminder
                    or (reminder.person, reminder.site) != (p.person, p.site)
                    or self._journal.now() < reminder.instant
                ):
                    raise Unavailable
                event = Notice(key, "reminder", p.site, reminder.text, reminder.instant)
                self._deliver(p.person, event)
                self._reminder("claim")
                del s.reminders[key]

        self._confirm("claim", key.hex, release)

    def preferences(self) -> Settings:
        p = self._live()
        with self._journal.transaction() as s:
            result = s.settings.get(p.person, Settings())
        self._live()
        return result

    def update_preferences(
        self,
        preferences: Preferences,
        language: str,
        *,
        expected: int,
        confirmed: bool = False,
    ) -> None:
        if confirmed is not True or type(expected) is not int:
            raise PermissionError
        p = self._live(write=True)
        settings = Settings(
            language=language,
            preferences=Preferences.model_validate(preferences.model_dump()),
            version=expected + 1,
        )
        with self._journal.transaction() as s:
            if s.settings.get(p.person, Settings()).version != expected:
                raise Conflict
            s.settings[p.person] = settings

    def profile(self):
        self._live()
        with self._journal.transaction() as s:
            return s.profiles[s.active]

    def introduction(self) -> str:
        settings = self.preferences()
        profile = self.profile()
        self._live()
        return profile.introduction(settings.preferences)


class Outbox:
    """Single writer. Use a protected directory dedicated to one account and station."""

    def __init__(self, directory: Path):
        if (
            directory.is_symlink()
            or not directory.is_dir()
            or directory.stat().st_mode & 0o077
        ):
            raise PermissionError
        self._directory = directory

    def put(
        self, session: Workflows, change: Change, *, confirmed=False, consent=False
    ) -> None:
        token = session.defer(change, confirmed=confirmed, consent=consent)
        target = self._directory / (sha256(token).hexdigest() + ".pending")
        with NamedTemporaryFile(dir=self._directory, delete=False) as out:
            staged = Path(out.name)
            try:
                out.write(token)
                out.flush()
                os.fsync(out.fileno())
                os.replace(staged, target)
            finally:
                staged.unlink(missing_ok=True)

    def expire(self, now: datetime) -> int:
        """Local housekeeping, independent of the authoritative server deadline."""
        if now.utcoffset() is None:
            raise ValueError
        removed = 0
        for pattern in ("*.pending", "*.conflict"):
            for path in self._directory.glob(pattern):
                if path.is_symlink() or not path.is_file():
                    raise PermissionError
                if now.timestamp() - path.stat().st_mtime >= 86400:
                    path.unlink()
                    removed += 1
        return removed

    def flush(self, session: Workflows) -> tuple[Receipt, ...]:
        files = sorted(self._directory.glob("*.pending"))[:20]
        if not files:
            return ()
        batch = []
        for path in files:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
                raise PermissionError
            token = path.read_bytes()
            if sha256(token).hexdigest() != path.stem:
                raise PermissionError
            batch.append(token)
        receipts = session.sync(tuple(batch))
        for path, receipt in zip(files, receipts, strict=True):
            if receipt.status == "conflict":
                path.replace(path.with_suffix(".conflict"))
            else:
                path.unlink()
        return receipts
