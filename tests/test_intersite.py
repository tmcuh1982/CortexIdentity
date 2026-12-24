"""Synthetic signatures and evidence only."""

import json
import sys
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from cortexidentity import intersite as api
from tests.test_wireless import review as review  # noqa: PLC0414
from tests.test_wireless import reviewer as reviewer  # noqa: PLC0414


def draft(stage):
    data = api.blank(stage)
    report = data["report"]
    report.update(
        source="terrain",
        visibility_ms=[5000] * 5 + [4999] * 95,
        transcription_ms=7,
        processing_ms=8,
        synthesis_ms=9,
    )
    for obj, field in ((report, "checks"), (data, "scenarios"), (data, "controls")):
        obj[field] = dict.fromkeys(obj[field], True)
    data.update(
        leaks=0,
        access_passed=12,
        access_total=12,
        questions=["correct_sourced"] * 27 + ["miss"] * 3,
        unknowns=[True, True],
    )
    return data


@pytest.fixture
def chain(tmp_path, review, reviewer):
    _, _, params = review
    root = tmp_path / "campaign"
    root.mkdir()
    pl = root / "PL"
    pl.mkdir()
    for path in tmp_path.iterdir():
        if path.is_file():
            (pl / path.name).write_bytes(path.read_bytes())
    owner = Ed25519PrivateKey.generate()
    plan = api.Plan(
        pl=params["expected"],
        pl_run=params["run"],
        pilot_run="4" * 64,
        pilot_client="5" * 64,
        robots_run="6" * 64,
        be_robot="7" * 64,
        unknown_count=2,
    )
    previous = pl
    for stage in ("pilot", "robots"):
        folder = root / stage
        folder.mkdir()
        data = draft(stage)
        data.update(
            previous=sha256((previous / "dossier.json").read_bytes()).hexdigest(),
            run=plan.pilot_run if stage == "pilot" else plan.robots_run,
            be=plan.pilot_client if stage == "pilot" else plan.be_robot,
        )
        for code in api.PROOFS:
            (folder / f"{code}.proof").write_bytes((stage + code).encode())
        (folder / "draft.json").write_text(json.dumps(data))
        raw = api.prepare(folder).encode()
        (folder / "dossier.json").write_bytes(raw)
        (folder / "dossier.sig").write_bytes(reviewer.sign(raw))
        if stage == "robots":
            (folder / "owner.sig").write_bytes(owner.sign(raw))
        previous = folder
    return {
        "root": root,
        "plan": plan,
        "reviewer": params["public_key"],
        "manifest": b"manifest",
        "owner": owner.public_key().public_bytes_raw(),
    }


def test_decisions(chain, monkeypatch, capsys):
    pilot = api.verify(stage="pilot", **chain)
    assert pilot["achat"] and not pilot["ouverture"]
    assert pilot["p95_ms"] == 4999 and pilot["correct_sourced"] == 27
    root = chain["root"]
    (root / "plan").write_text(chain["plan"].model_dump_json())
    for name in ("reviewer", "manifest", "owner"):
        (root / name).write_bytes(chain[name])
    args = [
        "intersite",
        "robots",
        str(root),
        *(str(root / k) for k in ("plan", "reviewer", "manifest", "owner")),
    ]
    monkeypatch.setattr(sys, "argv", args)
    assert api.main() == 0
    assert json.loads(capsys.readouterr().out)["ouverture"]
    (root / "robots" / "owner.sig").write_bytes(b"private-marker")
    assert api.main() == 2
    assert "private-marker" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "case",
    [
        "PL",
        "pilot",
        "robots",
        "manifest",
        "owner",
        "plan",
        "count",
        "signature",
        "duplicate",
    ],
)
def test_tamper(chain, case, reviewer):
    root = chain["root"]
    if case in ("PL", "pilot", "robots"):
        (root / case / "T05.proof").write_bytes(b"changed")
    elif case == "manifest":
        chain["manifest"] = b"changed"
    elif case == "owner":
        chain["owner"] = chain["reviewer"]
    elif case in ("plan", "count"):
        chain["plan"] = chain["plan"].model_copy(
            update={"pilot_client": "a" * 64}
            if case == "plan"
            else {"unknown_count": 1}
        )
    elif case == "signature":
        (root / "robots" / "dossier.sig").write_bytes(b"bad")
    else:
        path = root / "pilot" / "dossier.json"
        raw = b'{"stage":"pilot",' + path.read_bytes()[1:]
        path.write_bytes(raw)
        path.with_suffix(".sig").write_bytes(reviewer.sign(raw))
    with pytest.raises(ValueError):
        api.verify(stage="robots", **chain)


@pytest.mark.parametrize(
    "case",
    [
        "simulation",
        "p95",
        "quality",
        "unknown",
        "invented",
        "leak",
        "access",
        "controls",
        "scenario",
        "report",
        "prior",
    ],
)
def test_block(chain, case, reviewer):
    folder = chain["root"] / ("PL" if case == "prior" else "pilot")
    path = folder / "dossier.json"
    data = json.loads(path.read_bytes())
    if case in ("simulation", "prior"):
        data["report"]["source"] = "simulation"
    elif case == "p95":
        data["report"]["visibility_ms"][5] = 5000
    elif case == "quality":
        data["questions"][0] = "miss"
    elif case == "unknown":
        data["unknowns"][0] = False
    elif case == "invented":
        data["questions"][-1] = "invented"
    elif case == "leak":
        data["leaks"] = 1
    elif case == "access":
        data["access_passed"] = 11
    elif case == "controls":
        data["controls"]["survivor_access"] = False
    elif case == "scenario":
        data["scenarios"]["T18"] = False
    else:
        data["report"]["checks"]["BE_no_lateral"] = False
    raw = json.dumps(data).encode()
    path.write_bytes(raw)
    path.with_suffix(".sig").write_bytes(reviewer.sign(raw))
    for stage in ("pilot", "robots"):
        result = api.verify(stage=stage, **chain)
        assert not any(result[k] for k in ("achat", "ouverture", "terrain_conforme"))


@pytest.mark.parametrize(
    "case", ["missing", "duration", "short", "access", "extra", "type", "empty"]
)
def test_incomplete_or_inconsistent(chain, case):
    path = chain["root"] / "pilot" / "dossier.json"
    data = json.loads(path.read_bytes())
    if case == "missing":
        del data["scenarios"]["T01"]
    elif case == "duration":
        data["report"]["visibility_ms"].pop()
    elif case == "short":
        data["questions"].pop()
    elif case == "access":
        data["access_passed"] = 13
    elif case == "extra":
        data["controls"]["unknown"] = True
    elif case == "type":
        data["leaks"] = False
    else:
        data["unknowns"] = []
    with pytest.raises(ValueError):
        api.Campaign.model_validate(data).evaluate()


def test_link_is_signed(chain, reviewer):
    path = chain["root"] / "pilot" / "dossier.json"
    raw = path.read_bytes() + b"\n"
    path.write_bytes(raw)
    path.with_suffix(".sig").write_bytes(reviewer.sign(raw))
    assert api.verify(stage="pilot", **chain)["achat"]
    with pytest.raises(ValueError):
        api.verify(stage="robots", **chain)
