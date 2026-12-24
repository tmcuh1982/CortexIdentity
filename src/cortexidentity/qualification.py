"""Offline evaluation only. Never opens a device, listener or remote connection."""

import json
import sys
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

VERSION = "0.16.0"
LOCAL = (
    "T05_private_once",
    "T05_cross_device_replay_denied",
    "T06_speaker_interrupt",
    "T06_no_resume",
    "T14_https_only",
    "T14_mtls",
    "T14_no_lateral",
    "T14_no_public",
    "T14_no_daemon_sqlite_ollama_shell",
    "T14_revoke_open",
    "T14_reconnect_denied",
    "T14_network_withdrawn",
    "T15_private_boot",
    "T15_microphone_cut",
    "T15_camera_cut",
    "T15_motion_stop",
    "T15_audio_stop",
    "T15_buffers_empty",
    "T15_no_persistent_trace",
    "T15_restart_private",
    "T17_phone_webauthn",
    "T17_phone_lost_no_voice",
    "T17_fresh_approval",
    "keychain_locked_denied",
    "T13_sleep_no_cloud",
    "no_raw_media_export",
    "no_leak",
    "all_access_checks",
)
REMOTE = (
    "T09_disconnect",
    "T09_revoked_offline",
    "T09_reconnect_denied",
    "T12_simultaneous_isolation",
    "BE_https_only",
    "BE_no_lateral",
    "BE_no_public",
    "BE_revoked_denied",
    "BE_no_leak",
    "BE_all_access_checks",
)
Duration = Annotated[int, Field(gt=0)]


class Report(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    version: Literal["0.16.0"]
    source: Literal["simulation", "terrain"]
    stage: Literal["PL", "PL-BE"]
    checks: dict[str, bool]
    visibility_ms: list[Duration] = Field(max_length=100)
    transcription_ms: Duration
    processing_ms: Duration
    synthesis_ms: Duration

    def evaluate(self) -> dict[str, object]:
        remote = self.stage == "PL-BE"
        required = LOCAL + REMOTE if remote else LOCAL
        if set(self.checks) != set(required) or len(self.visibility_ms) != (
            100 if remote else 0
        ):
            raise ValueError
        failed = [key for key in required if not self.checks[key]]
        p95 = sorted(self.visibility_ms)[94] if remote else None
        if p95 is not None and p95 >= 5000:
            failed.append("p95")
        return {
            "version": VERSION,
            "stage": self.stage,
            "source": self.source,
            "failed": failed,
            "p95_ms": p95,
            "terrain_conforme": self.source == "terrain" and not failed,
        }


def template(stage: str) -> dict[str, object]:
    if stage not in ("PL", "PL-BE"):
        raise ValueError
    keys = LOCAL + REMOTE if stage == "PL-BE" else LOCAL
    return {
        "version": VERSION,
        "stage": stage,
        "source": "simulation",
        "checks": dict.fromkeys(keys, False),
        "visibility_ms": [],
        "transcription_ms": None,
        "processing_ms": None,
        "synthesis_ms": None,
    }


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def main() -> int:
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--template":
            print(json.dumps(template(sys.argv[2]), indent=2))
            return 0
        if len(sys.argv) != 1:
            raise ValueError
        raw = sys.stdin.buffer.read(16385)
        if len(raw) > 16384:
            raise ValueError
        result = Report.model_validate(
            json.loads(raw, object_pairs_hook=_unique)
        ).evaluate()
    except (ValueError, RecursionError, OSError):
        print("Procès-verbal invalide")
        return 2
    print(json.dumps(result))
    return 0 if result["terrain_conforme"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
