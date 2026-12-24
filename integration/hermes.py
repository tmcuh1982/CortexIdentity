"""Optional macOS Hermes identity-slot worker. No agent, provider or private input."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from cortexidentity.household import SYSTEM

_PROFILE = """
(version 1)
(deny default)
(allow signal (target self))

(allow sysctl-read)
(allow file-read* (literal "/dev/random"))
(allow file-read* file-map-executable
    (subpath "/System") (subpath "/usr/lib") (subpath "/usr/share")
    (subpath "/private/var/db/dyld") (subpath (param "APP"))
    (subpath (param "RUNTIME")) (literal "/dev/null") (literal "/dev/urandom"))
(allow file-read* file-write* (subpath (param "WORK")))
"""

_WORKER = """
import sys, os, ctypes
params = (ctypes.c_char_p * 7)(b"APP",os.fsencode(sys.argv[1]),b"RUNTIME",
    os.fsencode(sys.base_prefix),b"WORK",os.fsencode(os.getcwd()),None)
error = ctypes.c_char_p()
if ctypes.CDLL("/usr/lib/libsandbox.dylib").sandbox_init_with_parameters(
        sys.argv[3].encode(),0,params,ctypes.byref(error)):
    sys.exit(3)
from pathlib import Path
home = Path(os.environ["HERMES_HOME"])
try:
    Path(sys.argv[2]).read_bytes()
except PermissionError:
    pass
else:
    sys.exit(2)
sys.path[:0] = [sys.argv[1], sys.argv[1]+"/venv/lib/python3.11/site-packages"]
from agent.prompt_builder import load_soul_md
soul = load_soul_md(home_override=home)
if not soul:
    sys.exit(2)
sys.stdout.buffer.write(soul.encode())
"""


def isolated_identity(app: Path, runtime: Path) -> str:
    """Trusted Hermes installation and base Python prefix, never a user profile."""
    app, runtime = app.resolve(strict=True), runtime.resolve(strict=True)
    python = (runtime / "bin/python3.11").resolve(strict=True)
    if (
        not (app / "agent/prompt_builder.py").is_file()
        or not (runtime / "lib" / "python3.11" / "os.py").is_file()
    ):
        raise PermissionError
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        work = root / "worker"
        work.mkdir(mode=0o700)
        canary = root / "outside"
        canary.write_text("synthetic")
        (work / "SOUL.md").write_text(SYSTEM, encoding="utf-8")
        result = subprocess.run(
            [
                str(python),
                "-I",
                "-S",
                "-B",
                "-c",
                _WORKER,
                str(app),
                str(canary),
                _PROFILE,
            ],
            cwd=work,
            env={"HOME": str(work), "HERMES_HOME": str(work), "TMPDIR": str(work)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
        )
        if result.returncode or result.stdout != SYSTEM.encode():
            raise PermissionError
        return result.stdout.decode()
