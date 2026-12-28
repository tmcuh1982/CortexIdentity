"""Pilote WebAuthn local. Toutes les mutations passent par le même verrou."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from secrets import token_bytes, token_urlsafe
from threading import RLock
from time import monotonic

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    bytes_to_base64url,
    parse_authentication_credential_json,
    parse_registration_credential_json,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .identity import Account, Challenge, Identity, Operation, Session, WebAuthority
from .registry import Registry

UV = UserVerificationRequirement.REQUIRED


@dataclass
class _Key:
    subject: str
    public: bytes
    counter: int


def _client(raw: bytes) -> None:
    data = json.loads(raw)
    if data.get("crossOrigin", False) is not False or "topOrigin" in data:
        raise PermissionError


class Pilot:
    def __init__(
        self,
        host: str,
        clock: Callable[[], float] = monotonic,
        *,
        registry: Registry | None = None,
        port: int = 443,
    ):
        if (
            type(port) is not int
            or port not in (443, 9443)
            or len(host) > 253
            or "." not in host
            or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in host.split(".")
            )
        ):
            raise ValueError
        self.host = host
        self.http_host = host if port == 443 else f"{host}:{port}"
        self.origin = "https://" + self.http_host
        self._clock = clock
        self._lock = RLock()
        self._authority = WebAuthority(self.origin, self._verify, clock)
        self._keys: dict[bytes, _Key] = {}
        self._retired: set[bytes] = set()
        self._established: set[str] = set()
        self._handles: dict[str, bytes] = {}
        self._registrations: dict[str, tuple[bytes, float, str | None]] = {}
        self._logins: dict[str, tuple[bytes, float]] = {}
        self._active: dict[str, float] = {}

        self._registry = registry
        if registry is not None:
            state = registry.claim(self.origin)
            if state is None:
                self._save()
            else:
                try:
                    self._restore(state)
                except Exception:  # noqa: BLE001 - état inutilisable
                    registry.close()
                    raise PermissionError from None

    def _check(self) -> None:
        if self._registry is not None:
            self._registry.check()

    def _restore(self, state: dict[str, object]) -> None:
        handles, keys, retired = state["handles"], state["keys"], state["retired"]
        if (
            not isinstance(handles, dict)
            or not isinstance(keys, dict)
            or not isinstance(retired, list)
        ):
            raise PermissionError
        self._handles = {s: bytes.fromhex(h) for s, h in handles.items()}
        self._established = set(self._handles)
        self._retired = {bytes.fromhex(i) for i in retired}
        for identifier, (subject, public, counter) in keys.items():
            raw = bytes.fromhex(identifier)
            if (
                raw in self._retired
                or subject not in self._handles
                or type(counter) is not int
                or counter < 0
            ):
                raise PermissionError
            self._keys[raw] = _Key(subject, bytes.fromhex(public), counter)

    def _save(self) -> None:
        if self._registry is not None:
            self._registry.save(
                {
                    "handles": {s: self._handles[s].hex() for s in self._established},
                    "keys": {
                        i.hex(): [k.subject, k.public.hex(), k.counter]
                        for i, k in self._keys.items()
                    },
                    "retired": [i.hex() for i in self._retired],
                }
            )

    def bootstrap(self, subject: str) -> str:
        """Uniquement depuis le provisionnement administratif de confiance."""
        with self._lock:
            self._check()
            if not subject or subject in self._established:
                raise PermissionError
            self._handles[subject] = token_bytes(32)
            return self._register(subject, None)

    def _register(self, subject: str, token: str | None) -> str:
        nonce = token_bytes(32)
        self._registrations[subject] = nonce, self._clock() + 60, token
        return options_to_json(
            generate_registration_options(
                rp_id=self.host,
                rp_name=self.host,
                user_name=subject,
                user_id=self._handles[subject],
                challenge=nonce,
                timeout=60000,
                exclude_credentials=[
                    PublicKeyCredentialDescriptor(id=i)
                    for i, k in self._keys.items()
                    if k.subject == subject
                ],
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UV
                ),
            )
        )

    def enroll(self, subject: str, proof: str, token: str | None = None) -> None:
        with self._lock:
            self._check()
            pending = self._registrations.pop(subject, None)
            if not pending or pending[2] != token or self._clock() >= pending[1]:
                raise PermissionError
            if (
                token is not None
                and self.session(token).identity.account.subject != subject
            ):
                raise PermissionError
            try:
                credential = parse_registration_credential_json(proof)
                _client(credential.response.client_data_json)
                result = verify_registration_response(
                    credential=credential,
                    expected_challenge=pending[0],
                    expected_rp_id=self.host,
                    expected_origin=self.origin,
                    require_user_verification=True,
                )
            except Exception:  # noqa: BLE001 - aucune donnée du navigateur dans les erreurs
                raise PermissionError from None
            key = result.credential_id
            if (
                key != credential.raw_id
                or key in self._keys
                or key in self._retired
                or self._clock() >= pending[1]
            ):
                raise PermissionError
            if token is not None:
                self.session(token)
            self._established.add(subject)
            self._keys[key] = _Key(
                subject, result.credential_public_key, result.sign_count
            )

            self._save()

    def _options(self, nonce: bytes, key: bytes | None = None) -> str:
        return options_to_json(
            generate_authentication_options(
                rp_id=self.host,
                challenge=nonce,
                timeout=60000,
                user_verification=UV,
                allow_credentials=[PublicKeyCredentialDescriptor(id=key)]
                if key
                else [],
            )
        )

    def login_options(self) -> tuple[str, str]:
        with self._lock:
            self._check()
            now = self._clock()
            self._logins = {i: v for i, v in self._logins.items() if v[1] > now}
            if len(self._logins) >= 1024:
                raise PermissionError
            ticket, nonce = token_urlsafe(32), token_bytes(32)
            self._logins[ticket] = nonce, now + 60
            return ticket, self._options(nonce)

    def _assertion(
        self, nonce: bytes, proof: str, expected: str | None = None
    ) -> Identity:
        try:
            credential = parse_authentication_credential_json(proof)
            _client(credential.response.client_data_json)
            key = self._keys[credential.raw_id]
            identifier = bytes_to_base64url(credential.raw_id)
            if expected is not None and expected != identifier:
                raise PermissionError
            handle = credential.response.user_handle
            if (expected is None or handle is not None) and handle != self._handles[
                key.subject
            ]:
                raise PermissionError
            result = verify_authentication_response(
                credential=credential,
                expected_challenge=nonce,
                expected_origin=self.origin,
                expected_rp_id=self.host,
                credential_public_key=key.public,
                credential_current_sign_count=key.counter,
                require_user_verification=True,
            )
            if key.counter != result.new_sign_count:
                key.counter = result.new_sign_count
                self._save()
            return Identity(
                Account(self.origin, key.subject), "unverified", identifier, "webauthn"
            )
        except Exception:  # noqa: BLE001 - refus uniforme
            raise PermissionError from None

    def login(self, ticket: str, proof: str) -> str:
        with self._lock:
            self._check()
            pending = self._logins.pop(ticket, None)
            if not pending or self._clock() >= pending[1]:
                raise PermissionError
            identity = self._assertion(pending[0], proof)
            now = self._clock()
            if now >= pending[1]:
                raise PermissionError
            self._active = {t: d for t, d in self._active.items() if d > now}
            token = self._authority.open_verified(identity)
            self._active[token] = now + 120
            return token

    def session(self, token: str, *, touch: bool = False) -> Session:
        with self._lock:
            self._check()
            if token not in self._active or self._clock() >= self._active[token]:
                self._active.pop(token, None)
                raise PermissionError
            current = self._authority.resolve(token, self.origin)
            if touch:
                self._active[token] = self._clock() + 120
            return current

    def logout(self, token: str) -> None:
        with self._lock:
            self._check()
            self._active.pop(token, None)
            try:
                current = self._authority.resolve(token, self.origin)
            except PermissionError:
                return
            self._authority.revoke(current.reference, "session")

    def _verify(self, challenge: Challenge, proof: str) -> bool:
        identity = challenge.session.identity
        return (
            self._assertion(challenge.nonce.encode(), proof, identity.credential)
            == identity
        )

    def begin(self, token: str, operation: Operation) -> str:
        with self._lock:
            self._check()
            current = self.session(token)
            key = next(
                i
                for i in self._keys
                if bytes_to_base64url(i) == current.identity.credential
            )
            challenge = self._authority.begin_confirmation(token, operation)
            return self._options(challenge.nonce.encode(), key)

    def _consume(self, token: str, operation: Operation, proof: str) -> Session:
        self.session(token)
        self._authority.consume_confirmation(token, proof, operation)
        return self.session(token, touch=True)

    def deliver(
        self,
        token: str,
        operation: Operation,
        allowed: Callable[[Session, Operation], bool],
        emit: Callable[[], None],
    ) -> None:
        """Un fragment immédiat, lié à la session initiale de la tâche."""
        with self._lock:
            self._check()
            current = self.session(token)
            if (
                allowed(current, operation) is not True
                or self.session(token) != current
            ):
                raise PermissionError
            emit()

    def execute(
        self,
        token: str,
        operation: Operation,
        proof: str,
        allowed: Callable[[Session, Operation], bool],
        commit: Callable[[Operation], None],
    ) -> None:
        """Le site fournit sa politique et une écriture conditionnelle sur la version."""
        with self._lock:
            self._check()
            current = self._consume(token, operation, proof)
            if (
                allowed(current, operation) is not True
                or self.session(token) != current
            ):
                raise PermissionError
            commit(operation)

    def manage(self, token: str, action: str, proof: str | None = None) -> str:
        """Signer add ou recover avec la clé de la session courante."""
        with self._lock:
            self._check()
            identity = self.session(token).identity
            subject = identity.account.subject
            if action not in ("add", "recover"):
                raise PermissionError
            operation = Operation(action, "credentials", 1, subject, "account")
            if proof is None:
                return self.begin(token, operation)
            self._consume(token, operation, proof)
            if action == "add":
                return self._register(subject, token)
            self._registrations.pop(subject, None)
            for identifier, key in list(self._keys.items()):
                if (
                    key.subject == subject
                    and bytes_to_base64url(identifier) != identity.credential
                ):
                    self._remove(identifier)
            self._save()
            for other in list(self._active):
                try:
                    current = self.session(other)
                except PermissionError:
                    self._active.pop(other, None)
                    continue
                if current.identity.account == identity.account:
                    self.logout(other)
            return "{}"

    def _remove(self, identifier: bytes) -> None:
        self._authority.revoke(bytes_to_base64url(identifier), "credential")
        self._retired.add(identifier)
        del self._keys[identifier]

    def remove(self, subject: str, identifier: bytes) -> None:
        """Retrait administratif individuel, y compris en cas de perte."""
        with self._lock:
            self._check()
            key = self._keys.get(identifier)
            if not key or key.subject != subject:
                raise PermissionError
            self._remove(identifier)
            self._save()
