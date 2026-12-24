import json
import sys
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from cortexidentity import wireless
from cortexidentity.wireless import SCENARIOS, Configuration, blank, verify


@pytest.fixture
def reviewer():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def review(tmp_path, reviewer):
    payload = blank()
    cfg = payload["configuration"]
    for field in ("robot", "firmware", "system", "phone", "acl", "manifest", "service"):
        cfg[field] = sha256(field.encode()).hexdigest()
    cfg.update(transport="gateway", https_port=443)
    report = payload["report"]
    report.update(source="terrain", transcription_ms=5, processing_ms=6, synthesis_ms=7)
    report["checks"] = dict.fromkeys(report["checks"], True)
    obs = payload["observations"]
    for field in ("boot", "restart", "interrupted"):
        obs[field] = dict.fromkeys(obs[field], False)
        obs[field]["independent_stop"] = True
    for field in ("before", "after"):
        obs[field] = dict.fromkeys(obs[field], False)
    obs["before"].update(service=cfg["service"], https_port=443, connected=True)
    obs["after"].update(service=None, https_port=None)
    obs.update(
        boot_id="1" * 64,
        restart_id="2" * 64,
        private_deliveries=1,
        replay_deliveries=0,
        late_fragments=0,
        remote_calls=0,
        spoken_private=0,
        persistent_markers=0,
    )
    payload["run"] = "3" * 64
    for code in SCENARIOS:
        proof = code.encode()
        (tmp_path / f"{code}.proof").write_bytes(proof)
        payload["evidence"][code] = sha256(proof).hexdigest()
    key = reviewer

    def sign(raw=None):
        data = json.dumps(payload).encode() if raw is None else raw
        (tmp_path / "dossier.json").write_bytes(data)
        (tmp_path / "dossier.sig").write_bytes(key.sign(data))

    sign()
    return (
        payload,
        sign,
        {
            "public_key": key.public_key().public_bytes_raw(),
            "expected": Configuration.model_validate(cfg),
            "run": payload["run"],
        },
    )


def test_review_offline(tmp_path, review, monkeypatch, capsys):
    payload, sign, params = review
    (tmp_path / "key").write_bytes(params["public_key"])
    (tmp_path / "manifest").write_bytes(b"manifest")
    (tmp_path / "config").write_text(json.dumps(payload["configuration"]))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "wireless",
            str(tmp_path),
            str(tmp_path / "key"),
            str(tmp_path / "config"),
            str(tmp_path / "manifest"),
            params["run"],
        ],
    )
    assert wireless.main() == 0
    payload["report"]["source"] = "simulation"
    sign()
    assert wireless.main() == 1
    (tmp_path / "manifest").write_bytes(b"other")
    assert wireless.main() == 2
    assert params["run"] not in capsys.readouterr().out


@pytest.mark.parametrize(
    "case",
    [
        "proof",
        "key",
        "run",
        "tamper",
        "scope",
        "extra",
        "missing",
        "config",
        "duplicate",
    ],
)
def test_invalid_proof(tmp_path, review, case):
    data, sign, params = review
    if case == "proof":
        (tmp_path / "T06.proof").write_bytes(b"modified")
    elif case == "key":
        params["public_key"] = (
            Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        )
    elif case == "run":
        params["run"] = "4" * 64
    elif case == "tamper":
        with (tmp_path / "dossier.json").open("ab") as file:
            file.write(b" ")
    elif case == "scope":
        data["report"]["stage"] = "PL-BE"
        sign()
    elif case == "extra":
        data["secret"] = "marker"
        sign()
    elif case == "missing":
        (tmp_path / "T17.proof").unlink()
    elif case == "config":
        data["configuration"]["acl"] = "8" * 64
        sign()
    elif case == "duplicate":
        sign(b'{"run":"bad",' + json.dumps(data).encode()[1:])
    with pytest.raises(ValueError):
        verify(tmp_path, **params)


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("private_deliveries", 2, "T05"),
        ("replay_deliveries", 1, "T05"),
        ("late_fragments", 1, "T06"),
        ("remote_calls", 1, "T13"),
        ("restart_id", "1" * 64, "T15"),
        ("persistent_markers", 1, "T15"),
        ("spoken_private", 1, "T17"),
    ],
)
def test_readings_override_checked_boxes(tmp_path, review, field, value, code):
    data, sign, params = review
    data["observations"][field] = value
    sign()
    result = verify(tmp_path, **params)
    assert result["failed"] == [code] and not result["terrain_conforme"]


@pytest.mark.parametrize(
    "field", ["public", "lateral", "raw_media", "other_services", "connected"]
)
def test_revoke_requires_total_cut(tmp_path, review, field):
    data, sign, params = review
    data["observations"]["after"][field] = True
    sign()
    assert verify(tmp_path, **params)["failed"] == ["T14"]


def test_prepare_binds_all_proofs_without_approving(tmp_path, review):
    draft, sign, params = review
    draft["evidence"] = dict.fromkeys(SCENARIOS)
    (tmp_path / "draft.json").write_text(json.dumps(draft))
    raw = wireless.prepare(tmp_path).encode()
    assert json.loads(raw)["evidence"]["T05"] == sha256(b"T05").hexdigest()
    sign(raw)
    assert verify(tmp_path, **params)["terrain_conforme"]
    (tmp_path / "T14.proof").write_bytes(b"")
    with pytest.raises(ValueError):
        wireless.prepare(tmp_path)


@pytest.mark.parametrize(
    "output", ["microphone", "camera", "motion", "audio", "buffered"]
)
def test_restart_requires_private_state(tmp_path, review, output):
    data, sign, params = review
    data["observations"]["restart"][output] = True
    sign()
    assert verify(tmp_path, **params)["failed"] == ["T15"]
