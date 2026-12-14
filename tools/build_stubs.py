#!/usr/bin/env python3
"""Build native PyLOE stubs for target platforms.

Requires appropriate cross toolchains. This script is a scaffold for compiling
runtime/common stubs into platform launchers that can append/read PLOE containers.
"""
from __future__ import annotations
import argparse
import shutil
import subprocess
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", required=True, help="e.g. linux-x86_64")
    p.add_argument("--cc", default=None)
    args = p.parse_args()
    cc = args.cc or shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        print("No C compiler found")
        raise SystemExit(1)
    src = Path(__file__).resolve().parents[1] / "runtime/common/bootstrap.c"
    out = Path("build/stubs") / args.target / "pyloe-stub"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        print(f"Missing stub source: {src}")
        raise SystemExit(1)
    cmd = [cc, "-O2", "-o", str(out), str(src)]
    print(" ".join(cmd))
    subprocess.run(cmd, check=False)


if __name__ == "__main__":
    main()
