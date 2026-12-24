"""Offline phone challenges. Only the trusted host may route these requests."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from .authority import _Session
from .models import Name, Principal, Site
from .provisioned import ProvisionedAuthority
from .registry import RegistrySnapshot
from .storage import RegistryStore


class Operation(BaseModel):
    """Opaque references only. The host resolves them and checks permissions."""

    model_config = ConfigDict(
        frozen=True, strict=True, extra="forbid", revalidate_instances="always"
    )
    action: Name
    resource: Name
    recipient: Name
    channel: Literal["phone"]


@dataclass(frozen=True, slots=True, repr=False)
class Challenge:
    device: str
    site: Site
    person: str
    code: str
    operation: Operation | None
    expires_at: float


class PhoneProvider(Protocol):
    def validate(self, request: Challenge, response: str) -> str | None:
        """Return the independently verified person or None on rejection."""
        ...


def _matches(expected: str, supplied: str) -> bool:
    return (
        isinstance(supplied, str)
        and supplied.isascii()
        and compare_digest(expected, supplied)
    )


class SimulatedPhone:
    """One fictitious handset. Only its last explicit approval is outstanding."""

    def __init__(self, person: str) -> None:
        self._person = person
        self._approval: tuple[Challenge, str] | None = None
        self._lock = Lock()

    def approve(self, request: Challenge) -> str:
        """Test-only stand-in for a user's deliberate action on the phone."""
        with self._lock:
            if request.person != self._person:
                raise PermissionError
            response = token_urlsafe(32)
            self._approval = (request, response)
            return response

    def validate(self, request: Challenge, response: str) -> str | None:
        with self._lock:
            if self._approval is None:
                return None
            approved, expected = self._approval
            if approved != request or not _matches(expected, response):
                return None
            self._approval = None
            return self._person


@dataclass(frozen=True, slots=True)
class _Pending:
    request: Challenge
    proof: str | None = field(default=None, repr=False)


class PhoneAuthority(ProvisionedAuthority):
    """Require a phone proof for elevation. One pending request per session."""

    def __init__(
        self,
        *,
        provider: PhoneProvider,
        simulated_keys: Mapping[str, str],
        snapshot: RegistrySnapshot | None = None,
        store: RegistryStore | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        super().__init__(
            simulated_keys=simulated_keys, snapshot=snapshot, clock=clock, store=store
        )
        self._provider = provider
        self._pending: dict[str, _Pending] = {}

    def verify(self, device: str, token: str, verified_person: str) -> str:
        """Disable the host assertion path in phone mode."""
        with self._decision("verify", device):
            raise PermissionError

    def _drop(self, device: str) -> _Session | None:
        self._pending.pop(device, None)
        return super()._drop(device)

    def _revoke_sessions(self, person: str) -> None:
        super()._revoke_sessions(person)
        # Pairing happens on a public session, before Principal has a person.
        for device, pending in list(self._pending.items()):
            if pending.request.person == person:
                del self._pending[device]

    def _begin(
        self, p: Principal, person: str, operation: Operation | None, now: float
    ) -> Challenge:
        self._check_person(person)
        deadline = min(now + 60, self._sessions[p.device].expires_at)
        request = Challenge(
            p.device, p.site, person, token_urlsafe(16), operation, deadline
        )
        self._pending[p.device] = _Pending(request)
        return request

    def begin_pairing(self, device: str, token: str, person: str) -> Challenge:
        with self._decision("begin_pairing", device):
            now = self._now()
            p = self._resolve(device, token, now)
            if p.authenticated:
                raise PermissionError
            return self._begin(p, person, None, now)

    def begin_confirmation(
        self, device: str, token: str, operation: Operation
    ) -> Challenge:
        with self._decision("begin_confirmation", device):
            now = self._now()
            p = self._resolve(device, token, now)
            if p.person is None:
                raise PermissionError
            return self._begin(p, p.person, Operation.model_validate(operation), now)

    def _live(self, device: str, token: str, now: float) -> _Pending:
        self._resolve(device, token, now)
        pending = self._pending.get(device)
        if pending is None or now >= pending.request.expires_at:
            self._pending.pop(device, None)
            raise PermissionError
        self._check_person(pending.request.person)
        return pending

    def exchange(self, device: str, token: str, code: str, response: str) -> str:
        """Exchange a phone response for a single-use proof without extending time."""
        with self._decision("exchange_begin", device):
            pending = self._live(device, token, self._now())
            if pending.proof is not None or not _matches(pending.request.code, code):
                raise PermissionError
        # The provider may block. Recheck the exact request after the callback.
        person = self._provider.validate(pending.request, response)
        with self._decision("exchange", device):
            if (
                self._live(device, token, self._now()) is not pending
                or person != pending.request.person
            ):
                raise PermissionError
            proof = token_urlsafe(32)
            self._pending[device] = _Pending(pending.request, proof)
            return proof

    def _consume(
        self,
        device: str,
        token: str,
        proof: str,
        operation: Operation | None,
        now: float,
    ) -> Challenge:
        pending = self._live(device, token, now)
        if (
            pending.proof is None
            or not _matches(pending.proof, proof)
            or pending.request.operation != operation
        ):
            raise PermissionError
        del self._pending[device]
        return pending.request

    def finish_pairing(
        self, device: str, token: str, proof: str, *, preserve_deadline: bool = False
    ) -> str:
        with self._decision("finish_pairing", device):
            now = self._now()
            request = self._consume(device, token, proof, None, now)
            return self._issue(
                Principal(device=device, site=request.site, person=request.person),
                now,
                deadline=self._sessions[device].expires_at
                if preserve_deadline
                else None,
            )

    def consume_confirmation(
        self, device: str, token: str, proof: str, operation: Operation
    ) -> None:
        """Check and consume atomically. No policy decision or delivery here."""
        with self._decision("consume_confirmation", device):
            self._consume(
                device, token, proof, Operation.model_validate(operation), self._now()
            )
