"""WebAuthn ceremonies for a single trusted HTTPS host."""

import json
import re
from collections.abc import Callable
from secrets import token_bytes
from threading import Lock
from time import monotonic
from typing import Protocol

from pydantic import BaseModel, ConfigDict, TypeAdapter
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    parse_authentication_credential_json,
    parse_registration_credential_json,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .models import Name
from .phone import Challenge


class Vault(Protocol):
    def read(self, account: str) -> str | None: ...
    def write(self, account: str, value: str) -> None: ...


class MacKeychain:
    """Explicit native backend only. No plugin discovery or plaintext fallback."""

    def __init__(self) -> None:
        from keyring.backends.macOS import Keyring

        if Keyring.priority <= 0:
            raise PermissionError
        self._backend = Keyring()  # type: ignore[no-untyped-call]

    def read(self, account: str) -> str | None:
        value: str | None = self._backend.get_password(
            "local.cortexidentity.v1", account
        )
        return value

    def write(self, account: str, value: str) -> None:
        self._backend.set_password("local.cortexidentity.v1", account, value)


class _Credential(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", ser_json_bytes="base64", val_json_bytes="base64"
    )
    identifier: bytes
    public_key: bytes
    handle: bytes
    counter: int


def _check_client(data: bytes) -> None:
    client = json.loads(data)
    if (
        not isinstance(client, dict)
        or client.get("crossOrigin", False) is not False
        or "topOrigin" in client
    ):
        raise PermissionError


class Passkeys:
    """One credential per person. Enrollment is exclusively administrative."""

    def __init__(
        self, rp_id: str, vault: Vault, *, clock: Callable[[], float] = monotonic
    ) -> None:
        if (
            len(rp_id) > 253
            or "." not in rp_id
            or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in rp_id.split(".")
            )
        ):
            raise ValueError("Expected a DNS host")
        self._rp = rp_id
        self._vault = vault
        self._clock = clock
        self._lock = Lock()
        self._pending: dict[str, tuple[bytes, bytes, float]] = {}
        self._account = "credentials:" + rp_id
        self._codec = TypeAdapter(dict[Name, _Credential])

    def _records(self) -> dict[str, _Credential]:
        raw = self._vault.read(self._account)
        return {} if raw is None else self._codec.validate_json(raw)

    def _save(self, records: dict[str, _Credential]) -> None:
        self._vault.write(self._account, self._codec.dump_json(records).decode())

    def begin_enrollment(self, person: str) -> str:
        person = TypeAdapter(Name).validate_python(person, strict=True)
        with self._lock:
            records = self._records()
            if person in records:
                raise PermissionError
            challenge, handle = token_bytes(32), token_bytes(32)
            self._pending[person] = challenge, handle, self._clock() + 60
            return options_to_json(
                generate_registration_options(
                    rp_id=self._rp,
                    rp_name="CortexIdentity",
                    user_name=person,
                    user_id=handle,
                    challenge=challenge,
                    authenticator_selection=AuthenticatorSelectionCriteria(
                        resident_key=ResidentKeyRequirement.REQUIRED,
                        user_verification=UserVerificationRequirement.REQUIRED,
                    ),
                )
            )

    def finish_enrollment(self, person: str, response: str) -> None:
        with self._lock:
            pending = self._pending.pop(person, None)
            if pending is None or not self._clock() < pending[2]:
                raise PermissionError
            challenge, handle, _ = pending
            records = self._records()
            try:
                credential = parse_registration_credential_json(response)
                _check_client(credential.response.client_data_json)
                result = verify_registration_response(
                    credential=credential,
                    expected_challenge=challenge,
                    expected_rp_id=self._rp,
                    expected_origin="https://" + self._rp,
                    require_user_verification=True,
                )
            except (WebAuthnException, ValueError, TypeError, KeyError):
                raise PermissionError from None
            if person in records or any(
                r.identifier == result.credential_id for r in records.values()
            ):
                raise PermissionError
            records[person] = _Credential(
                identifier=result.credential_id,
                public_key=result.credential_public_key,
                handle=handle,
                counter=result.sign_count,
            )
            self._save(records)

    def remove(self, person: str) -> None:
        """Trusted host must suspend the person in the authority before removal."""
        with self._lock:
            self._pending.pop(person, None)
            records = self._records()
            records.pop(person, None)
            self._save(records)

    def options(self, request: Challenge) -> str:
        with self._lock:
            record = self._records().get(request.person)
            if not record or not self._clock() < request.expires_at:
                raise PermissionError
            return options_to_json(
                generate_authentication_options(
                    rp_id=self._rp,
                    challenge=request.code.encode("ascii"),
                    allow_credentials=[
                        PublicKeyCredentialDescriptor(id=record.identifier)
                    ],
                    user_verification=UserVerificationRequirement.REQUIRED,
                )
            )

    def validate(self, request: Challenge, response: str) -> str | None:
        with self._lock:
            records = self._records()
            record = records.get(request.person)
            if not record or not self._clock() < request.expires_at:
                return None
            try:
                credential = parse_authentication_credential_json(response)
                _check_client(credential.response.client_data_json)
                if (
                    credential.raw_id != record.identifier
                    or credential.response.user_handle not in (None, record.handle)
                ):
                    return None
                result = verify_authentication_response(
                    credential=credential,
                    expected_challenge=request.code.encode("ascii"),
                    expected_rp_id=self._rp,
                    expected_origin="https://" + self._rp,
                    credential_public_key=record.public_key,
                    credential_current_sign_count=record.counter,
                    require_user_verification=True,
                )
            except (
                WebAuthnException,
                ValueError,
                TypeError,
                KeyError,
                PermissionError,
            ):
                return None
            if result.new_sign_count != record.counter:
                records[request.person] = record.model_copy(
                    update={"counter": result.new_sign_count}
                )
                self._save(records)
            return request.person
