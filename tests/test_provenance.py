from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from cortexidentity.provenance import local_instant, timestamp


def test_source_timezone():
    instant = datetime(2026, 1, 1, 23, 30, tzinfo=UTC)
    assert timestamp(instant, "BE") == "2026-01-02T00:30:00+01:00 Europe/Brussels"
    assert timestamp(instant, "PL").endswith("Europe/Warsaw")
    with pytest.raises(PermissionError):
        timestamp(instant, "XX")


def test_spring_gap_and_fall_overlap():
    zone = ZoneInfo("Europe/Warsaw")
    with pytest.raises(ValueError):
        local_instant(datetime(2026, 3, 29, 2, 30, tzinfo=zone), "PL")
    with pytest.raises(ValueError):
        local_instant(datetime(2026, 1, 1), "PL")
    for fold in (0, 1):
        assert local_instant(
            datetime(2026, 10, 25, 2, 30, tzinfo=zone, fold=fold), "PL"
        ) == datetime(2026, 10, 25, fold, 30, tzinfo=UTC)
