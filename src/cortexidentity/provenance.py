"""Public presentation metadata only. Authorization remains with the host."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from .models import Site


def zone(site: Site) -> ZoneInfo:
    if site not in ("PL", "BE"):
        raise PermissionError
    return ZoneInfo("Europe/Warsaw" if site == "PL" else "Europe/Brussels")


def local_instant(local: datetime, site: Site) -> datetime:
    """Reject naive dates, missing wall times and implicit choices on DST overlap."""
    tz = zone(site)
    if local.utcoffset() is None:
        raise ValueError
    instant = local.astimezone(UTC)
    wall = instant.astimezone(tz)
    if (
        wall.replace(tzinfo=None) != local.replace(tzinfo=None)
        or wall.utcoffset() != local.utcoffset()
    ):
        raise ValueError
    return instant


def timestamp(captured: datetime, site: Site) -> str:
    if captured.utcoffset() is None:
        raise ValueError
    tz = zone(site)
    return f"{captured.astimezone(tz).isoformat(timespec='seconds')} {tz.key}"
