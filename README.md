# PyLoaderOnEverything (PyLOE)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

A Python engine/toolchain for packaging Python applications into self-contained artifacts with an embedded Python runtime, standard library, dependencies, user code/data, compression, and optional obfuscation.

Repository: https://github.com/speedhackerz/PyLoE

## Goals

- Run Python code with bundled interpreter + stdlib + dependencies + system libs where feasible.
- Package into a single distributable artifact with embedded payload.
- Generate targets for Linux, Windows, macOS, and Android across common architectures.
- Provide CLI, TUI, and GUI frontends over the same build pipeline.
- Support multiplexed (parallel) target builds via `--jobs`.

## Supported targets (architecture intent)

| Format | OS | Architectures |
|---|---|---|
| ELF | Linux | x86_64, x86_32, arm64/aarch64, arm32 |
| PE/EXE | Windows | x86_64, x86_32, arm64 |
| Mach-O / .app | macOS | x86_64, arm64, universal2 |
| APK | Android | arm64-v8a, armeabi-v7a, x86_64, x86 |

## Safety guardrail: binary merge

The merge/wrapper feature is intended only for binaries you own or have explicit permission to modify. It requires `--i-own-this-binary`. PyLOE does not support stealth patching or infection-style behavior.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev,compress]"

pyloe targets
pyloe doctor
pyloe build --entry app.py --target linux-x86_64-elf --output dist/ --jobs 4
```

Output lands in `dist/<target>/`; a machine-readable summary is written to `dist/build-report.json`.

## Frontends

- **CLI**: `pyloe build --help`
- **TUI**: `pyloe-tui`
- **GUI**: `pyloe-gui`

All three frontends produce the same `BuildSpec` and use the same multiplexed pipeline.

## Build spec

See [`docs/build-spec.md`](docs/build-spec.md) and [`src/pyloe/config/schema.py`](src/pyloe/config/schema.py).

## Status

This repository contains the engine architecture, pipeline, target backends, and frontend interfaces. Some target backends require external toolchains/SDKs and runtime artifacts (Android SDK/NDK, macOS codesign tools, cross-compilers, pinned CPython runtimes). `pyloe doctor` reports missing prerequisites.

## License

GNU General Public License v3.0 or later. See [`LICENSE`](LICENSE).

## Author

speedhackerz <speedhackerz@noreply>
