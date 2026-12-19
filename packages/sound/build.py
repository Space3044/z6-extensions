#!/usr/bin/env python3
"""Build only SOUND.PATCH.  Same options as
../build_packages.py (see ../common/cli.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "common"))
from cli import main  # noqa: E402

if __name__ == "__main__":
    main(kinds=("sound",))
