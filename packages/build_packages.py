#!/usr/bin/env python3
"""Build all nine Z6 feature packages (or a named subset).

    python3 build_packages.py --stock-eg /path/eg1620_038000.bi \
        --out-dir build

Host addresses come from the loader build's
loader-manifest.json and the resident fingerprint from the
release-manifest.json next to it (see common/cli.py for the
exact resolution and overrides).  GRID, PIXEL, AF and REMOTE
additionally need clang + ld.lld + nm for their C cores
(byte-identity with clang 23.1.8; the other five packages are
unaffected).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "common"))
from cli import main  # noqa: E402

if __name__ == "__main__":
    main()
