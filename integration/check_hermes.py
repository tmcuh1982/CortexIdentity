"""Run only with trusted application source and Python runtime paths."""

import sys
from pathlib import Path

from .hermes import isolated_identity

if __name__ == "__main__":
    isolated_identity(Path(sys.argv[1]), Path(sys.argv[2]))
    print("Hermes household identity OK")
