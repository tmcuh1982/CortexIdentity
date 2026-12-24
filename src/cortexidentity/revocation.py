"""Trusted host contracts and durable work. Never persist credentials or payloads."""

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from .models import Name


class RevocationPending(PermissionError):
    """The host must keep the affected channels closed and retry."""


class RevocationTarget(Protocol):
    """Synchronous, repeatable invalidations. Raise on missing confirmation."""

    def revoke_device(self, device: str, /) -> object: ...
    def revoke_person(self, person: str, /) -> object: ...


class PolicyTarget(Protocol):
    def revoke(self, person: str, /) -> object: ...


class Invalidation(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    scope: Literal["device", "person"]
    subject: Name
    target: Name


class Revocations(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    targets: tuple[Name, ...] = ()
    pending: tuple[Invalidation, ...] = ()
