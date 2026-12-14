#!/usr/bin/env python3
"""Fetch/prepare pinned CPython runtimes for PyLOE targets.

This is a scaffold: production use should download checksummed prebuilt runtimes
from a trusted source and verify signatures/hashes before caching.
"""
from __future__ import annotations
from pathlib import Path
import argparse
import json


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", action="append", required=True)
    p.add_argument("--cache", default=str(Path.home() / ".cache/pyloe/runtimes"))
    args = p.parse_args()
    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)
    manifest = {"runtimes": []}
    for t in args.target:
        d = cache / t
        d.mkdir(parents=True, exist_ok=True)
        (d / "RUNTIME_MISSING.txt").write_text(
            f"Runtime for {t} not downloaded. Configure a trusted runtime source.\n", encoding="utf-8"
        )
        manifest["runtimes"].append({"target": t, "status": "missing", "path": str(d)})
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
