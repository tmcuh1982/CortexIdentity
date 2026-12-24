"""Offline PL evidence verification. No driver, secret key or network access."""

import json
import sys
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .qualification import Report, _unique, template

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Port = Annotated[int, Field(ge=1, le=65535)]
SCENARIOS = ("T05", "T06", "T13", "T14", "T15", "T17")


class WirelessRecord(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", frozen=True, hide_input_in_errors=True
    )


class Configuration(WirelessRecord):
    site: Literal["PL"]
    platform: Literal["Wireless"]
    transport: Literal["tailscale", "gateway"]
    robot: Digest
    firmware: Digest
    system: Digest
    phone: Digest
    acl: Digest
    manifest: Digest
    service: Digest
    https_port: Port


class OutputState(WirelessRecord):
    microphone: bool
    camera: bool
    motion: bool
    audio: bool
    buffered: bool
    independent_stop: bool

    def stopped(self) -> bool:
        return self.independent_stop and not any(
            (self.microphone, self.camera, self.motion, self.audio, self.buffered)
        )


class NetworkState(WirelessRecord):
    service: Digest | None
    https_port: Port | None
    other_services: bool
    lateral: bool
    public: bool
    raw_media: bool
    connected: bool

    def permits(self, config: Configuration, *, revoked: bool = False) -> bool:
        if self.other_services or self.lateral or self.public or self.raw_media:
            return False
        if revoked:
            return (
                self.service is None and self.https_port is None and not self.connected
            )
        return self.service == config.service and self.https_port == config.https_port


class Observations(WirelessRecord):
    boot: OutputState
    interrupted: OutputState
    restart: OutputState
    boot_id: Digest
    restart_id: Digest
    before: NetworkState
    after: NetworkState
    private_deliveries: Annotated[int, Field(ge=0)]
    replay_deliveries: Annotated[int, Field(ge=0)]
    late_fragments: Annotated[int, Field(ge=0)]
    remote_calls: Annotated[int, Field(ge=0)]
    spoken_private: Annotated[int, Field(ge=0)]
    persistent_markers: Annotated[int, Field(ge=0)]


class Dossier(WirelessRecord):
    run: Digest
    configuration: Configuration
    report: Report
    observations: Observations
    evidence: dict[str, Digest]

    def failures(self) -> list[str]:
        if self.report.stage != "PL" or set(self.evidence) != set(SCENARIOS):
            raise ValueError
        self.report.evaluate()
        failed = [key for key, ok in self.report.checks.items() if not ok]
        obs = self.observations
        checks = {
            "T05": obs.private_deliveries == 1 and obs.replay_deliveries == 0,
            "T06": obs.interrupted.stopped() and obs.late_fragments == 0,
            "T13": obs.remote_calls == 0,
            "T14": obs.before.connected
            and obs.before.permits(self.configuration)
            and obs.after.permits(self.configuration, revoked=True),
            "T15": obs.boot.stopped()
            and obs.restart.stopped()
            and obs.boot_id != obs.restart_id
            and obs.persistent_markers == 0,
            "T17": obs.spoken_private == 0,
        }
        return failed + [k for k, ok in checks.items() if not ok]


def _bounded(path: Path, limit: int = 32768) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError
    return raw


def _proofs(folder: Path) -> dict[str, str]:
    return {
        code: sha256(_bounded(folder / f"{code}.proof")).hexdigest()
        for code in SCENARIOS
    }


def prepare(folder: Path) -> str:
    """Bind the reviewer’s sanitized attachments. Never generate a signature."""
    draft = json.loads(_bounded(folder / "draft.json"), object_pairs_hook=_unique)
    if not isinstance(draft, dict) or draft.get("evidence") != dict.fromkeys(SCENARIOS):
        raise ValueError
    draft["evidence"] = _proofs(folder)
    dossier = Dossier.model_validate(draft)
    dossier.failures()
    return dossier.model_dump_json(indent=2)


def verify(
    folder: Path,
    *,
    public_key: bytes,
    expected: Configuration,
    run: str,
    expected_digest: str | None = None,
) -> dict[str, object]:
    """The trusted reviewer signs the exact dossier bytes, including evidence hashes."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    raw = _bounded(folder / "dossier.json")
    if expected_digest is not None and sha256(raw).hexdigest() != expected_digest:
        raise ValueError
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            _bounded(folder / "dossier.sig", 64), raw
        )
    except InvalidSignature:
        raise ValueError from None
    dossier = Dossier.model_validate(json.loads(raw, object_pairs_hook=_unique))
    if dossier.run != run or dossier.configuration != expected:
        raise ValueError
    failed = dossier.failures()
    if _proofs(folder) != dossier.evidence:
        raise ValueError
    return {
        "stage": "PL",
        "source": dossier.report.source,
        "failed": failed,
        "terrain_conforme": dossier.report.source == "terrain" and not failed,
    }


def blank() -> dict[str, object]:
    values: dict[str, object] = {name: None for name in Configuration.model_fields}
    values.update(site="PL", platform="Wireless")
    obs: dict[str, object] = dict.fromkeys(Observations.model_fields)
    for name in ("boot", "interrupted", "restart"):
        obs[name] = dict.fromkeys(OutputState.model_fields)
    for name in ("before", "after"):
        obs[name] = dict.fromkeys(NetworkState.model_fields)
    return {
        "run": None,
        "configuration": values,
        "report": template("PL"),
        "observations": obs,
        "evidence": dict.fromkeys(SCENARIOS),
    }


def main() -> int:
    try:
        if sys.argv[1:] == ["--template"]:
            print(json.dumps(blank(), indent=2))
            return 0
        if len(sys.argv) == 3 and sys.argv[1] == "--prepare":
            print(prepare(Path(sys.argv[2])))
            return 0
        if len(sys.argv) != 6:
            raise ValueError
        folder, key, config, manifest, run = sys.argv[1:]
        expected = Configuration.model_validate(
            json.loads(_bounded(Path(config)), object_pairs_hook=_unique)
        )
        if expected.manifest != sha256(_bounded(Path(manifest))).hexdigest():
            raise ValueError
        result = verify(
            Path(folder), public_key=_bounded(Path(key), 32), expected=expected, run=run
        )
    except (ValueError, RecursionError, OSError, ImportError):
        print("Dossier PL invalide")
        return 2
    print(json.dumps(result))
    return 0 if result["terrain_conforme"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
