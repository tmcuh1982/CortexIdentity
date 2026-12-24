import json
import subprocess
import sys

import pytest

from cortexidentity.qualification import Report, template
from cortexidentity.station import Controls, StationFleet


def sample(stage="PL-BE"):
    data = template(stage)
    data.update(source="terrain", transcription_ms=10, processing_ms=12, synthesis_ms=8)
    data["checks"] = dict.fromkeys(data["checks"], True)
    if stage == "PL-BE":
        data["visibility_ms"] = [8000] * 5 + [4999] * 95
    return data


def test_threshold_and_stage():
    data = sample()
    assert Report.model_validate(data).evaluate()["terrain_conforme"]
    data["visibility_ms"][5] = 5000
    assert Report.model_validate(data).evaluate()["failed"] == ["p95"]
    data["visibility_ms"].pop()
    with pytest.raises(ValueError):
        Report.model_validate(data).evaluate()
    data = sample("PL")
    assert Report.model_validate(data).evaluate()["p95_ms"] is None
    data["source"] = "simulation"
    assert not Report.model_validate(data).evaluate()["terrain_conforme"]


def test_every_check_required():
    for key in sample()["checks"]:
        data = sample()
        data["checks"][key] = False
        assert Report.model_validate(data).evaluate()["failed"] == [key]
        del data["checks"][key]
        with pytest.raises(ValueError):
            Report.model_validate(data).evaluate()


@pytest.mark.parametrize(
    "raw",
    [
        '{"source":"terrain","source":"simulation"}',
        json.dumps({**sample(), "secret": "marker"}),
        json.dumps(sample()).replace("true", "1"),
        '{"marker":' + "1" * 17000 + "}",
    ],
)
def test_invalid_input_never_echoed(raw):
    result = subprocess.run(
        [sys.executable, "-m", "cortexidentity.qualification"],
        input=raw,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2 and result.stdout == "Procès-verbal invalide\n"
    assert not result.stderr


def test_shutdown_attempts_every_control_and_withdrawal():
    log = []

    def action(name):
        def run():
            log.append(name)
            if name == "camera" and len(log) > 6:
                raise RuntimeError("marker")
            return True

        return run

    names = ["mic", "camera", "motion", "audio", "purge", "disconnect"]
    fleet = StationFleet(lambda _: action("withdraw")())
    station = fleet.prepare(
        "a", Controls(*(action(n) for n in names), lambda: True, lambda: True)
    )
    assert log == names
    with pytest.raises(PermissionError):
        station.check()
    station.arm(local_consent=True)
    with pytest.raises(PermissionError):
        fleet.revoke_device("a")
    assert log == names * 2 + ["withdraw"]
    with pytest.raises(PermissionError):
        station.check()


@pytest.mark.parametrize("consent", [False, None, 1, "yes"])
def test_explicit_consent_only(consent):
    station = StationFleet(lambda _: True).prepare("a", Controls(*([lambda: True] * 8)))
    with pytest.raises(PermissionError):
        station.arm(local_consent=consent)
    with pytest.raises(PermissionError):
        station.arm(local_consent=True)


def test_replacement_and_device_binding():
    controls = Controls(*([lambda: True] * 8))
    fleet = StationFleet(lambda _: True)
    first = fleet.prepare("a", controls)
    first.arm(local_consent=True)
    second = fleet.prepare("a", controls)
    for station in (first, second):
        with pytest.raises(PermissionError):
            station.check()
    second.arm(local_consent=True)
    with pytest.raises(PermissionError):
        second.bind("b", lambda: None)
    with pytest.raises(PermissionError):
        second.check()
