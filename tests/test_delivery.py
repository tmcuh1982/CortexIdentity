import json
import tomllib
from types import SimpleNamespace

import pytest

from cortexidentity.qualification import VERSION
from delivery.check import pytest_sessionfinish as finish
from integration.release import DELIVERY, ROOT, fingerprint, host_files


def test_release_versions_agree():
    report = json.loads((DELIVERY / "manifest.json").read_bytes())
    for directory in (ROOT, DELIVERY):
        project = tomllib.loads((directory / "pyproject.toml").read_text())["project"]
        assert project["version"] == VERSION
    assert report["packages"]["cortexidentity"] == {
        "version": VERSION,
        "sha256": fingerprint(ROOT / "src" / "cortexidentity"),
    }
    assert report["host"] == host_files()


@pytest.mark.parametrize("reason", ["skipped", "xfailed", "xpassed", "deselected"])
def test_missing_evidence_blocks_release(reason):
    reporter = SimpleNamespace(stats={reason: [1]})
    manager = SimpleNamespace(get_plugin=lambda _: reporter)
    session = SimpleNamespace(
        config=SimpleNamespace(pluginmanager=manager), exitstatus=0
    )
    finish(session, 0)
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED
