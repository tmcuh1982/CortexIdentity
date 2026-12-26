"""Compare the release lock, approved Python sources and installed packages."""

import hashlib
import json
import sys
import tomllib
from importlib import import_module, metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DELIVERY = ROOT / "delivery"
DEPENDENCIES = ("pydantic", "httpx", "webauthn", "cryptography", "keyring")
ADAPTERS = (
    "production",
    "mac_storage",
    "gateway",
    "household",
    "journal",
    "workflows",
    "hermes",
    "reachy",
    "recovery",
    "release",
)
PROJECTS = (
    "CortexIdentity",
    "CortexMemory",
    "CortexPolicy",
    "CortexReachy",
    "CortexMux",
)


def fingerprint(root: Path) -> str:
    files = sorted(root.rglob("*.py"))
    if not files:
        raise PermissionError
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def host_files() -> dict[str, str]:
    return {
        name: hashlib.sha256(
            (ROOT / "integration" / f"{name}.py").read_bytes()
        ).hexdigest()
        for name in ADAPTERS
    }


def candidate() -> dict:
    lock = (DELIVERY / "uv.lock").read_bytes()
    versions = {
        p["name"]: p["version"] for p in tomllib.loads(lock.decode())["package"]
    }
    packages = {}
    for project in PROJECTS:
        name = project.lower()
        repo = ROOT.parent / project if project != "CortexIdentity" else ROOT
        info = tomllib.loads((repo / "pyproject.toml").read_text())["project"]
        if info["name"] != name or info["version"] != versions[name]:
            raise PermissionError
        packages[name] = {
            "version": versions[name],
            "sha256": fingerprint(repo / "src" / name),
        }
    return {
        "lock": hashlib.sha256(lock).hexdigest(),
        "packages": packages,
        "host": host_files(),
        "dependencies": {n: versions[n] for n in DEPENDENCIES},
    }


def verify_release(*, sources: bool = False) -> None:
    report = json.loads((DELIVERY / "manifest.json").read_bytes())
    if (
        set(report["packages"]) != {p.lower() for p in PROJECTS}
        or set(report["dependencies"]) != set(DEPENDENCIES)
        or report["host"] != host_files()
        or report["lock"]
        != hashlib.sha256((DELIVERY / "uv.lock").read_bytes()).hexdigest()
        or (sources and report != candidate())
    ):
        raise PermissionError
    versions = {name: entry["version"] for name, entry in report["packages"].items()}
    versions.update(report["dependencies"])
    for name, version in versions.items():
        dist = metadata.distribution(name)
        package = Path(dist.locate_file(name)).resolve()
        if (
            dist.version != version
            or not package.is_relative_to(Path(sys.prefix).resolve())
            or (
                name in report["packages"]
                and fingerprint(package) != report["packages"][name]["sha256"]
            )
        ):
            raise PermissionError
        module = import_module(name)
        if (
            Path(module.__file__).resolve().parent != package
            or getattr(module, "__version__", dist.version) != dist.version
        ):
            raise PermissionError


if __name__ == "__main__":
    if sys.argv[1:] == ["--candidate"]:
        print(json.dumps(candidate(), indent=2, sort_keys=True))
    else:
        verify_release(sources=True)
        print("Distributions et sources conformes")
