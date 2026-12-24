"""Offline release gate. Run from the repository with the delivery interpreter."""

import os
import subprocess
import sys

import pytest

from integration.release import ROOT, verify_release


def pytest_sessionfinish(session, exitstatus):
    """Treat optional test skips as missing evidence in the release environment."""
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is None or any(
        reporter.stats.get(key)
        for key in ("skipped", "xfailed", "xpassed", "deselected")
    ):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def main():
    verify_release(sources=True)
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "PYTEST"))
    }
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    for group in (
        ["tests"],
        [
            "integration/test_gateway_robot.py",
            "integration/test_reachy.py",
            "integration/test_household.py",
        ],
        [
            "integration/recette_0110.py",
            "integration/recette_0120.py",
            "integration/recette_0130.py",
            "integration/recette_0140.py",
            "integration/recette_0150.py",
            "integration/recette_0160.py",
        ],
        ["../CortexPolicy/tests", "../CortexReachy/tests"],
        ["../CortexMemory/tests"],
    ):
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "-p",
                "delivery.check",
                "--tb=short",
                *group,
            ],
            cwd=ROOT,
            env=env,
            check=True,
        )
    subprocess.run(
        ["node", "--test", "integration/passkeys.test.mjs"],
        cwd=ROOT,
        env=env,
        check=True,
    )


if __name__ == "__main__":
    main()
