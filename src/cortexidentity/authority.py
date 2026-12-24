"""Session transitions are serialized within one Authority instance."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from math import isfinite
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic

from .models import Principal, Site

_SESSION_SECONDS = 300


@dataclass(frozen=True, slots=True)
class _Session:
    principal: Principal
    token: str = field(repr=False)
    expires_at: float


class Authority:
    """Issue one active session per robot. Administrative calls are host-only."""

    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._sessions: dict[str, _Session] = {}
        self._lock = Lock()

    @contextmanager
    def _decision(self, operation: str, device: str | None) -> Iterator[None]:
        with self._lock:
            yield

    # Private helpers run with the lock held, including across token rotation.
    def _now(self) -> float:
        now = self._clock()
        if not isfinite(now):
            raise PermissionError
        return now

    def _drop(self, device: str) -> _Session | None:
        return self._sessions.pop(device, None)

    def _issue(
        self, principal: Principal, now: float, *, deadline: float | None = None
    ) -> str:
        expires = now + _SESSION_SECONDS
        if deadline is not None:
            expires = min(expires, deadline)
        token = token_urlsafe(32)
        self._drop(principal.device)
        self._sessions[principal.device] = _Session(principal, token, expires)
        return token

    def _current(self, device: str, now: float) -> _Session:
        session = self._sessions.get(device)
        if session is None:
            raise PermissionError
        if now >= session.expires_at:
            self._drop(device)
            raise PermissionError
        return session

    def _resolve(self, device: str, token: str, now: float) -> Principal:
        session = self._current(device, now)
        if (
            not isinstance(token, str)
            or not token.isascii()
            or not compare_digest(session.token, token)
        ):
            raise PermissionError
        return session.principal

    def start(self, device: str, site: Site) -> str:
        """Start public after the host authenticates the device and site."""
        principal = Principal(device=device, site=site)
        with self._decision("start", device):
            return self._issue(principal, self._now())

    def resolve(self, device: str, token: str) -> Principal:
        """Return a snapshot. Recheck the original credential before each use."""
        with self._decision("resolve", device):
            return self._resolve(device, token, self._now())

    def session_deadline(self, device: str, token: str) -> datetime:
        """Conservative UTC ceiling for the host. Monotonic expiry remains authoritative."""
        with self._decision("session_deadline", device):
            utc = datetime.now(UTC)
            now = self._now()
            self._resolve(device, token, now)
            return utc + timedelta(seconds=self._sessions[device].expires_at - now)

    def end_if_current(self, device: str, token: str) -> None:
        """A failed task must never close a newer conversation."""
        with self._decision("end", device):
            session = self._sessions.get(device)
            if (
                session
                and isinstance(token, str)
                and token.isascii()
                and compare_digest(session.token, token)
            ):
                self._drop(device)

    def _check_person(self, person: str) -> None:
        """The legacy host already checked eligibility. Registries may veto."""

    def verify(self, device: str, token: str, verified_person: str) -> str:
        """Rotate a public credential after external proof of identity."""
        with self._decision("verify", device):
            now = self._now()
            p = self._resolve(device, token, now)
            if p.authenticated or not verified_person:
                raise PermissionError
            self._check_person(verified_person)
            return self._issue(
                Principal(device=device, site=p.site, person=verified_person), now
            )

    def interrupt(self, device: str) -> str:
        """Replace a live session with a fresh public one on the same site."""
        with self._decision("interrupt", device):
            # Even if the clock or token generator fails, the old session is gone.
            previous = self._drop(device)
            now = self._now()
            if previous is None or now >= previous.expires_at:
                raise PermissionError
            return self._issue(
                Principal(device=device, site=previous.principal.site), now
            )

    def end(self, device: str) -> None:
        """Immediately close the device session."""
        with self._decision("end", device):
            self._drop(device)

    def revoke(self, person: str) -> None:
        """End all active sessions of a resident without suspending the account."""
        with self._decision("revoke", None):
            self._revoke_sessions(person)

    def _revoke_sessions(self, person: str) -> None:
        for device, session in list(self._sessions.items()):
            if session.principal.person == person:
                self._drop(device)
