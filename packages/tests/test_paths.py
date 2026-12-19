"""Shared paths for the package tests.

``$Z6_BUILD_DIR`` is the loader build directory (loader-eg.bin +
loader-manifest.json; default ../../loader/build).  Test copies
of the nine packages, stamped at that build's *base* resident,
live in ``$Z6_PACKAGE_TEST_DIR`` (default
``$Z6_BUILD_DIR/packages-test``); tests/run.sh builds them.
``$Z6_STOCK_EG`` is the user's stock C 3.80 EG.  No firmware or
prebuilt package ships in this repository.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parent
LOADER_SRC = PACKAGES.parent / "loader" / "src"
BUILD = Path(os.environ.get("Z6_BUILD_DIR")
             or PACKAGES.parent / "loader" / "build")
PKGS = Path(os.environ.get("Z6_PACKAGE_TEST_DIR")
            or BUILD / "packages-test")
STOCK_EG = os.environ.get("Z6_STOCK_EG")
for _p in (str(LOADER_SRC), str(PACKAGES / "common"), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
