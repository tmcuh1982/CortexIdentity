"""Contrats serveur et autorité éphémère pour la recette hors ligne."""

from collections.abc import Callable
from dataclasses import dataclass, field
from secrets import token_urlsafe
from threading import RLock
from time import monotonic
from typing import Literal, Protocol


@dataclass(frozen=True)
class Account:
    issuer: str
    subject: str


@dataclass(frozen=True)
class Identity:
    account: Account
    device: str
    credential: str
    method: str


@dataclass(frozen=True)
class Session:
    application: str
    identity: Identity
    reference: str
    expires_at: float


@dataclass(frozen=True)
class Operation:
    action: str
    resource: str
    version: int
    recipient: str
    channel: str


@dataclass(frozen=True)
class Challenge:
    session: Session
    operation: Operation
    nonce: str = field(repr=False)
    expires_at: float


class Verifier(Protocol):
    def __call__(self, challenge: Challenge, proof: str, /) -> bool:
        """Vérifier la preuve utilisateur pour ce défi et cette origine."""
        ...


Scope = Literal["session", "device", "credential", "account"]


class WebAuthority:
    """Une instance par origine HTTPS configurée par le serveur."""

    def __init__(
        self, application: str, verify: Verifier, clock: Callable[[], float] = monotonic
    ):
        self._application = application
        self._verify = verify
        self._clock = clock
        self._lock = RLock()
        self._sessions: dict[str, Session] = {}
        self._pending: dict[str, Challenge] = {}
        self._blocked: set[tuple[Scope, str | Account]] = set()

    def open_verified(self, identity: Identity) -> str:
        """Entrée de confiance après authentification locale, jamais une route HTTP."""
        with self._lock:
            self._purge()
            if any(
                (scope, target) in self._blocked
                for scope, target in (
                    ("account", identity.account),
                    ("device", identity.device),
                    ("credential", identity.credential),
                )
            ):
                raise PermissionError
            token = token_urlsafe(32)
            self._sessions[token] = Session(
                self._application, identity, token_urlsafe(24), self._clock() + 300
            )
            return token

    def _drop(self, token: str) -> None:
        self._sessions.pop(token, None)
        self._pending.pop(token, None)

    def _purge(self) -> None:
        now = self._clock()
        for token, session in list(self._sessions.items()):
            if now >= session.expires_at:
                self._drop(token)

    def resolve(self, session: str, application: str) -> Session:
        with self._lock:
            current = self._sessions.get(session)
            if current is None or application != self._application:
                raise PermissionError
            if not self._clock() < current.expires_at:
                self._drop(session)
                raise PermissionError
            return current

    def begin_confirmation(self, session: str, operation: Operation) -> Challenge:
        with self._lock:
            current = self.resolve(session, self._application)
            challenge = Challenge(
                current,
                operation,
                token_urlsafe(32),
                min(current.expires_at, self._clock() + 60),
            )
            self._pending[session] = challenge
            return challenge

    def consume_confirmation(
        self, session: str, proof: str, operation: Operation
    ) -> None:
        with self._lock:
            current = self.resolve(session, self._application)
            challenge = self._pending.pop(session, None)
            if (
                challenge is None
                or challenge.session != current
                or challenge.operation != operation
                or not self._clock() < challenge.expires_at
            ):
                raise PermissionError
        try:
            verified = self._verify(challenge, proof)
        except Exception:  # noqa: BLE001 - masquer les erreurs du fournisseur
            raise PermissionError from None
        with self._lock:
            if (
                verified is not True
                or self.resolve(session, self._application) != current
                or not self._clock() < challenge.expires_at
            ):
                raise PermissionError

    def revoke(self, target: str | Account, scope: Scope) -> None:
        """Références administratives locales, jamais le cookie de session."""
        with self._lock:
            if scope not in ("account", "device", "credential", "session") or (
                isinstance(target, Account) != (scope == "account")
            ):
                raise ValueError
            if scope != "session":
                self._blocked.add((scope, target))
            for token, current in list(self._sessions.items()):
                identity = current.identity
                if {
                    "account": identity.account,
                    "credential": identity.credential,
                    "device": identity.device,
                    "session": current.reference,
                }[scope] == target:
                    self._drop(token)
