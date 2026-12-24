"""Optional adapter for the sibling single-threaded simulators, outside the wheel."""

from collections.abc import Callable, Iterable
from typing import Literal

from cortexmemory import Unavailable
from cortexmemory.service import Device, Request, Service
from cortexpolicy import Policy
from cortexreachy import Robot

from cortexidentity import (
    Operation,
    PhoneAuthority,
    Principal,
    SessionGuard,
    SimulatedPhone,
)


class LinkedRobot(Robot):
    """The host provisions the same synthetic device key in both services."""

    def __init__(
        self,
        device: Device,
        key: str,
        auth: PhoneAuthority,
        policy: Policy,
        memory: Service,
    ) -> None:
        auth.bind_revocations(memory, policy)
        self._identity = auth
        super().__init__(device, key, auth, policy, memory)

    def revoke_person(self, person: str) -> None:
        self._identity.revoke(person)

    def _open(self) -> str:
        return self._identity.start(self.device.name, self.device.site, key=self._key)

    def _resolve(self, token: str) -> Principal:
        return self._identity.resolve(self.device.name, token)

    def close(self) -> None:
        """End only this conversation, including its queued memory output."""
        self._pending = None
        self._cue = "uncertain"
        try:
            self._identity.end_if_current(self.device.name, self._token)
        finally:
            if hasattr(self, "_request"):
                self._close_memory(self._request)

    def reset(self) -> None:
        if hasattr(self, "_token"):
            self.close()
        self._pending = None
        self._cue = "uncertain"
        self._token = self._open()
        try:
            p = self._resolve(self._token)
            deadline = self._identity.session_deadline(p.device, self._token)
            self._request = self._memory.start(
                p.device, self._key, p.site, expires_at=deadline
            )
            self._principal()
        except Exception:
            self.close()
            raise

    def _close_memory(self, request: Request) -> None:
        if request.device != self.device.name:
            return
        try:
            self._memory.end(request)
        except Unavailable:
            # Expired, disconnected or already replaced. Never close a newer request.
            pass

    def simulate_phone(self, person: str) -> None:
        raise PermissionError

    def pair(self, person: str, phone: SimulatedPhone) -> None:
        device = self.device.name
        public = self._token
        challenge = self._identity.begin_pairing(device, public, person)
        proof = self._identity.exchange(
            device, public, challenge.code, phone.approve(challenge)
        )
        self._elevate(public, proof)

    def _elevate(self, public: str, proof: str) -> None:
        self._check_link(public, self._request)
        self._token = self._identity.finish_pairing(
            self.device.name, public, proof, preserve_deadline=True
        )
        try:
            p = self._resolve(self._token)
            if p.person is None:
                raise PermissionError
            self._request = self._memory.elevate(self._request, p.person)
            self._principal()
        except Exception:
            self.close()
            raise

    def _check_link(self, token: str, request: Request) -> Principal:
        if token != self._token or request is not self._request:
            raise PermissionError
        try:
            p = self._resolve(token)
            binding = self._memory.session_binding(request)
            if (binding.device, binding.site, binding.person) != (
                p.device,
                p.site,
                p.person,
            ):
                raise PermissionError
            return p
        except (Unavailable, PermissionError, OSError, ValueError):
            self.close()
            raise PermissionError from None

    def _principal(self) -> Principal:
        return self._check_link(self._token, self._request)

    def _task(self, allowed: Callable[[Principal], bool]) -> SessionGuard:
        token, request = self._token, self._request

        def check_binding() -> None:
            self._check_link(token, request)

        return SessionGuard(
            self._identity,
            self.device.name,
            token,
            allowed=allowed,
            check_binding=check_binding,
        )

    def confirm_phone(self, operation: Operation, phone: SimulatedPhone) -> str:
        """Trusted test harness only. A proof does not grant permission to read."""
        self._principal()
        device, token = self.device.name, self._token
        challenge = self._identity.begin_confirmation(device, token, operation)
        return self._identity.exchange(
            device, token, challenge.code, phone.approve(challenge)
        )

    def deliver_phone(
        self,
        operation: Operation,
        proof: str,
        *,
        authorize: Callable[[Principal, Operation], bool],
        available: Callable[[], bool],
        deliver: Callable[[Principal, Operation], None],
    ) -> None:
        task = self._task(lambda p: p.authenticated)
        task.deliver_phone(
            operation, proof, authorize=authorize, available=available, deliver=deliver
        )

    def guard(self, scope: Literal["home", "shared"]) -> SessionGuard:
        return self._task(lambda p: self._rules.allows(p, "read", scope, origin=p.site))

    def recall(self, query: str, scope: Literal["home", "shared"]) -> list[str]:
        task = self.guard(scope)
        lines = super().recall(query, scope)
        task.check()
        return lines

    def respond(
        self,
        query: str,
        scope: Literal["home", "shared"],
        model: Callable[[list[str]], Iterable[str]],
        emit: Callable[[str], None],
    ) -> None:
        self.guard(scope).stream(lambda: self.recall(query, scope), model, emit)
