from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pyloe.config.schema import TargetSpec


@dataclass
class RuntimeBundle:
    target: TargetSpec
    root: Path
    python_executable: Path | None
    stdlib_path: Path | None
    lib_paths: list[Path]
    version: str
    metadata: dict


class RuntimeProvider(Protocol):
    name: str

    def resolve(self, target: TargetSpec, cache_dir: Path) -> RuntimeBundle:
        ...
