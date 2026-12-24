from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Name = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
Site = Literal["BE", "PL"]


class Principal(BaseModel):
    """Server-side binding of device, site and optional verified resident."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    device: Name
    site: Site
    person: Name | None = None

    @property
    def authenticated(self) -> bool:
        """Identity status only. Permissions must be checked separately."""
        return self.person is not None
