"""Shared path resolution for the Z6 loader build.

No firmware ships in this repository. The stock Z6 C 3.80 EG
(eg1620_038000.bi, extracted by the user from their own
Z_6_0380.bin) is supplied via --stock-eg or $Z6_STOCK_EG.
Build products (loader-eg.bin, loader-manifest.json, *.PATCH)
go to --out-dir / $Z6_BUILD_DIR, default loader/build/
(git-ignored).
"""
import os
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent
LOADER_DIR = SRC_DIR.parent


def build_dir(explicit=None):
    d = Path(explicit or os.environ.get("Z6_BUILD_DIR")
             or LOADER_DIR / "build")
    d.mkdir(parents=True, exist_ok=True)
    return d


def stock_eg(explicit=None):
    p = explicit or os.environ.get("Z6_STOCK_EG")
    if not p:
        raise SystemExit(
            "stock Z6 C 3.80 EG required: pass --stock-eg PATH "
            "or set Z6_STOCK_EG (eg1620_038000.bi extracted "
            "from your own Z_6_0380.bin; no firmware is "
            "bundled in this repository)")
    return Path(p)
