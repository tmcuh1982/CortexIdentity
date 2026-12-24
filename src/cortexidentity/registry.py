"""Versioned configuration for offline simulation. No credentials or sessions."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .models import Name, Site

Room = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", strict=True, revalidate_instances="always"
    )


class Device(_Record):
    device: Name
    key_ref: Name
    site: Site
    room: Room
    status: Literal["active", "suspended", "revoked"]
    version: int = Field(ge=1)

    @property
    def timezone(self) -> str:
        return "Europe/Warsaw" if self.site == "PL" else "Europe/Brussels"


class Person(_Record):
    person: Name
    status: Literal["active", "suspended"]


class RegistrySnapshot(_Record):
    schema_version: Literal[1]
    devices: tuple[Device, ...]
    persons: tuple[Person, ...]

    @model_validator(mode="after")
    def unique_bindings(self) -> Self:
        if (
            len({d.device for d in self.devices}) != len(self.devices)
            or len({d.key_ref for d in self.devices}) != len(self.devices)
            or len({p.person for p in self.persons}) != len(self.persons)
        ):
            raise ValueError("Duplicate registry binding")
        return self
