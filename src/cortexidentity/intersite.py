"""Offline PL–BE review. No enrollment, purchase or access changes."""

import json
import sys
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from . import wireless
from .qualification import Report, _unique, template
from .wireless import Configuration, Digest, WirelessRecord, _bounded

SCENARIOS = tuple(f"T{i:02}" for i in range(1, 19))
PROOFS = (*SCENARIOS, "visibility", "questions", "unknowns")
EXTRA = (
    "distinct_speakers",
    "distinct_recipients",
    "language_isolation",
    "survivor_access",
    "pending_write_denied",
    "no_replaced_samples",
    "monotonic_clock",
    "natural_questions",
)
Stage = Literal["pilot", "robots"]
Count = Annotated[int, Field(ge=0)]
Positive = Annotated[int, Field(gt=0)]


class Plan(WirelessRecord):
    """External trust anchors supplied by operations, never read from a submission."""

    pl: Configuration
    pl_run: Digest
    pilot_run: Digest
    pilot_client: Digest
    unknown_count: Annotated[int, Field(ge=1, le=500)]
    robots_run: Digest | None = None
    be_robot: Digest | None = None


class Campaign(WirelessRecord):
    stage: Stage
    run: Digest
    previous: Digest
    be: Digest
    report: Report
    scenarios: dict[str, bool]
    controls: dict[str, bool]
    leaks: Count
    access_total: Positive
    access_passed: Count
    questions: list[Literal["correct_sourced", "miss", "invented"]] = Field(
        min_length=30, max_length=30
    )
    unknowns: list[bool] = Field(min_length=1, max_length=500)
    evidence: dict[str, Digest]

    def evaluate(self) -> dict[str, object]:
        if (
            self.report.stage != "PL-BE"
            or set(self.scenarios) != set(SCENARIOS)
            or set(self.controls) != set(EXTRA)
            or set(self.evidence) != set(PROOFS)
            or self.access_passed > self.access_total
        ):
            raise ValueError
        result = self.report.evaluate()
        failed = result["failed"]
        if not isinstance(failed, list):
            raise TypeError
        failed.extend(k for k in SCENARIOS if not self.scenarios[k])
        failed.extend(k for k in EXTRA if not self.controls[k])
        score = self.questions.count("correct_sourced")
        for code, ok in {
            "no_leaks": self.leaks == 0,
            "access": self.access_passed == self.access_total,
            "quality": score >= 27,
            "no_invention": "invented" not in self.questions and all(self.unknowns),
        }.items():
            if not ok:
                failed.append(code)
        return {
            "stage": self.stage,
            "source": self.report.source,
            "failed": failed,
            "p95_ms": result["p95_ms"],
            "correct_sourced": score,
            "transcription_ms": self.report.transcription_ms,
            "processing_ms": self.report.processing_ms,
            "synthesis_ms": self.report.synthesis_ms,
            "terrain_conforme": self.report.source == "terrain" and not failed,
        }


def blank(stage: str) -> dict[str, object]:
    if stage not in ("pilot", "robots"):
        raise ValueError
    return {
        "stage": stage,
        "run": None,
        "previous": None,
        "be": None,
        "report": template("PL-BE"),
        "scenarios": dict.fromkeys(SCENARIOS, False),
        "controls": dict.fromkeys(EXTRA, False),
        "leaks": None,
        "access_total": None,
        "access_passed": None,
        "questions": [None] * 30,
        "unknowns": [],
        "evidence": dict.fromkeys(PROOFS),
    }


def _proofs(folder: Path) -> dict[str, str]:
    return {
        code: sha256(_bounded(folder / f"{code}.proof")).hexdigest() for code in PROOFS
    }


def prepare(folder: Path) -> str:
    data = json.loads(_bounded(folder / "draft.json"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.get("evidence") != dict.fromkeys(PROOFS):
        raise ValueError
    data["evidence"] = _proofs(folder)
    campaign = Campaign.model_validate(data)
    campaign.evaluate()
    return campaign.model_dump_json(indent=2)


def _signed(key: bytes, signature: Path, raw: bytes) -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        Ed25519PublicKey.from_public_bytes(key).verify(_bounded(signature, 64), raw)
    except InvalidSignature:
        raise ValueError from None


def verify(
    root: Path,
    stage: str,
    plan: Plan,
    reviewer: bytes,
    manifest: bytes,
    owner: bytes | None = None,
) -> dict[str, object]:
    if (
        stage not in ("pilot", "robots")
        or plan.pl.manifest != sha256(manifest).hexdigest()
        or plan.pl_run == plan.pilot_run
        or plan.pilot_client == plan.pl.robot
    ):
        raise ValueError
    if stage == "robots" and (
        plan.robots_run in (None, plan.pl_run, plan.pilot_run)
        or plan.be_robot in (None, plan.pilot_client, plan.pl.robot)
        or owner is None
        or owner == reviewer
    ):
        raise ValueError
    folder = root / "PL"
    previous = _bounded(folder / "dossier.json")
    result = wireless.verify(
        folder,
        public_key=reviewer,
        expected=plan.pl,
        run=plan.pl_run,
        expected_digest=sha256(previous).hexdigest(),
    )
    for name, run, device in (
        ("pilot", plan.pilot_run, plan.pilot_client),
        ("robots", plan.robots_run, plan.be_robot),
    ):
        if not result["terrain_conforme"]:
            break
        folder = root / name
        raw = _bounded(folder / "dossier.json")
        _signed(reviewer, folder / "dossier.sig", raw)
        campaign = Campaign.model_validate(json.loads(raw, object_pairs_hook=_unique))
        if (
            campaign.stage != name
            or campaign.run != run
            or campaign.be != device
            or campaign.previous != sha256(previous).hexdigest()
            or len(campaign.unknowns) != plan.unknown_count
            or campaign.evidence != _proofs(folder)
        ):
            raise ValueError
        result = campaign.evaluate()
        if name == "robots" and result["terrain_conforme"]:
            if owner is None:
                raise ValueError
            _signed(owner, folder / "owner.sig", raw)
        previous = raw
        if name == stage:
            break
    return {
        **result,
        "achat": stage == "pilot" and result["terrain_conforme"] is True,
        "ouverture": stage == "robots" and result["terrain_conforme"] is True,
    }


def main() -> int:
    try:
        args = sys.argv[1:]
        if len(args) == 2 and args[0] == "--template":
            print(json.dumps(blank(args[1]), indent=2))
            return 0
        if len(args) == 2 and args[0] == "--prepare":
            print(prepare(Path(args[1])))
            return 0
        if not args or (args[0], len(args)) not in (("pilot", 5), ("robots", 6)):
            raise ValueError
        stage, root, plan, key, manifest, *owner = args
        result = verify(
            Path(root),
            stage,
            Plan.model_validate(
                json.loads(_bounded(Path(plan)), object_pairs_hook=_unique)
            ),
            _bounded(Path(key), 32),
            _bounded(Path(manifest)),
            _bounded(Path(owner[0]), 32) if owner else None,
        )
    except (ValueError, OSError, RecursionError, ImportError):
        print("Dossier intersite invalide")
        return 2
    print(json.dumps(result))
    return 0 if result["terrain_conforme"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
