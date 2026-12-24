"""PL qualification with a synthetic physical control plane and TLS in memory."""

from dataclasses import replace
from hashlib import sha256

import pytest

from cortexidentity import RevocationPending
from cortexidentity.bench import Reading, WirelessStation, local_media
from cortexidentity.wireless import Configuration, NetworkState, OutputState

from .production import ProductionHost
from .recette_0120 import gateway as gateway  # noqa: PLC0414
from .recette_0120 import homes as homes  # noqa: PLC0414
from .recette_0120 import local as local  # noqa: PLC0414
from .recette_0120 import setup_host as setup_host  # noqa: PLC0414
from .release import DELIVERY


@pytest.fixture
def pilot(setup_host):
    config, opening, _, events, item = setup_host
    auth = config["authority"]
    settings = Configuration(
        site="PL",
        platform="Wireless",
        transport="tailscale",
        robot=auth.snapshot().devices[0].key_ref,
        firmware="1" * 64,
        system="2" * 64,
        phone="3" * 64,
        acl="4" * 64,
        service="5" * 64,
        https_port=443,
        manifest=sha256((DELIVERY / "manifest.json").read_bytes()).hexdigest(),
    )
    state = {
        "connected": False,
        "access": True,
        "boot": "6" * 64,
        "stale": False,
        "withdrawn": True,
        "physical": {},
        "network": {},
        "config": settings,
    }
    calls = []

    def observe(nonce):
        outputs = {
            "microphone": False,
            "camera": False,
            "audio": False,
            "motion": False,
            "buffered": False,
            "independent_stop": True,
        }
        net = {
            "service": settings.service if state["access"] else None,
            "https_port": 443 if state["access"] else None,
            "connected": state["connected"],
            "lateral": False,
            "public": False,
            "other_services": False,
            "raw_media": False,
        }
        return Reading(
            challenge="0" * 64 if state["stale"] else nonce,
            boot_id=state["boot"],
            configuration=state["config"],
            outputs=OutputState(**(outputs | state["physical"])),
            network=NetworkState(**(net | state["network"])),
        )

    class Media:
        def stop_recording(self):
            calls.append("microphone")

        def stop_playing(self):
            calls.append("audio")

    def disconnect():
        state["connected"] = False
        return True

    def withdraw(device):
        state["access"] = not state["withdrawn"]
        return device == "a"

    config.pop("withdraw")
    driver = replace(opening.pop("controls"), disconnect=disconnect)
    config["wireless"] = WirelessStation(
        configuration=settings,
        device="a",
        drivers=local_media(Media(), driver),
        observe=observe,
        withdraw=withdraw,
    )
    accept = opening["accept_peer"]

    def connect():
        state["connected"] = True
        calls.append("connect")
        return accept()

    opening["accept_peer"] = connect
    return config, opening, state, calls, events, item


def test_pl_turn(pilot):
    config, opening, state, calls, events, item = pilot
    host = ProductionHost(**config)
    turn = host.open(**opening)
    assert calls == ["microphone", "audio", "connect"]
    turn.login("demo")
    turn.read_private(item.id, item.version)
    assert events[-1] == ("demo", item.id)
    turn.summary("", "home")
    assert events[-1].startswith("home (PL, fixture, ")
    assert events[-1].endswith(" Europe/Warsaw, home)")
    host.revoke_device(console="a", target="a")
    assert not state["connected"] and not state["access"]
    with pytest.raises(PermissionError):
        host.open(**opening)


@pytest.mark.parametrize(
    "fault",
    [
        "microphone",
        "camera",
        "audio",
        "motion",
        "buffered",
        "independent_stop",
        "lateral",
        "public",
        "other_services",
        "raw_media",
        "https_port",
        "stale",
        "site",
        "acl",
    ],
)
def test_no_connection_on_fault(pilot, fault):
    config, opening, state, calls, *_ = pilot
    if fault == "stale":
        state["stale"] = True
    elif fault == "site":
        opening["device"] = opening["device"].model_copy(update={"site": "BE"})
    elif fault == "acl":
        state["config"] = state["config"].model_copy(update={"acl": "0" * 64})
    elif fault in OutputState.model_fields:
        state["physical"][fault] = fault != "independent_stop"
    else:
        state["network"][fault] = 8000 if fault == "https_port" else True
    with pytest.raises(PermissionError):
        ProductionHost(**config).open(**opening)
    assert "connect" not in calls


def test_false_network_ack(pilot):
    config, opening, state, *_ = pilot
    host = ProductionHost(**config)
    turn = host.open(**opening)
    turn.login("demo")
    state["withdrawn"] = False
    with pytest.raises(RevocationPending):
        host.revoke_device(console="a", target="a")
    assert not state["connected"]
    assert config["authority"].pending_revocations
    state["withdrawn"] = True
    config["authority"].retry_revocations()
    assert not config["authority"].pending_revocations


@pytest.mark.parametrize("event", ["restart", "network"])
def test_drift_during_turn(pilot, event):
    config, opening, state, _, events, _ = pilot
    turn = ProductionHost(**config).open(**opening)
    turn.login("demo")
    if event == "restart":
        state["boot"] = "7" * 64
    else:
        state["network"]["lateral"] = True
    with pytest.raises(PermissionError):
        turn.summary("", "home")
    assert not state["connected"] and events == [None]
