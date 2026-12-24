"""Cooperative checkpoints for a single task on the trusted host."""

from collections.abc import Callable, Iterable
from threading import Event
from typing import TypeVar

from .authority import Authority
from .models import Principal
from .phone import Operation, PhoneAuthority

_T = TypeVar("_T")


class SessionGuard:
    """Pin the original credential, never a cached principal or a robot's latest token."""

    def __init__(
        self,
        authority: Authority,
        device: str,
        token: str,
        *,
        allowed: Callable[[Principal], bool],
        check_binding: Callable[[], None] | None = None,
    ) -> None:
        self._authority = authority
        self._device = device
        self._token = token
        self._allowed = allowed
        self._check_binding = check_binding
        self._stopped = Event()
        self.check()

    def cancel(self) -> None:
        """Permanently stop this task without closing other tasks on the device."""
        self._stopped.set()

    def check(self) -> Principal:
        """Check both sides of the host decision without locking external code."""
        if self._stopped.is_set():
            raise PermissionError
        try:
            if self._check_binding is not None:
                self._check_binding()
            principal = self._authority.resolve(self._device, self._token)
            if not principal.authenticated or self._allowed(principal) is not True:
                raise PermissionError
            if self._check_binding is not None:
                self._check_binding()
            current = self._authority.resolve(self._device, self._token)
            if self._stopped.is_set() or current != principal:
                raise PermissionError
            return current
        except Exception:
            self.cancel()
            raise

    def stream(
        self,
        read: Callable[[], _T],
        model: Callable[[_T], Iterable[str]],
        emit: Callable[[str], None],
    ) -> None:
        """Run one scoped read, model submission and interruptible sequence of outputs."""
        try:
            self.check()
            context = read()
            self.check()
            parts = iter(model(context))
            while True:
                self.check()
                try:
                    part = next(parts)
                except StopIteration:
                    return
                self.check()
                emit(part)
        finally:
            self.cancel()

    def deliver_phone(
        self,
        operation: Operation,
        proof: str,
        *,
        authorize: Callable[[Principal, Operation], bool],
        available: Callable[[], bool],
        deliver: Callable[[Principal, Operation], None],
    ) -> None:
        """Dispatch only to the host's private adapter, never to the model or voice."""
        try:
            operation = Operation.model_validate(operation)
            principal = self.check()
            if (
                not isinstance(self._authority, PhoneAuthority)
                or authorize(principal, operation) is not True
                or available() is not True
            ):
                raise PermissionError
            self.check()
            self._authority.consume_confirmation(
                self._device, self._token, proof, operation
            )
            principal = self.check()
            if authorize(principal, operation) is not True or available() is not True:
                raise PermissionError
            deliver(self.check(), operation)
        finally:
            self.cancel()
