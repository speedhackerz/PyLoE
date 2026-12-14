from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pyloe.config.schema import BuildSpec, TargetSpec
from pyloe.container.format import PloeContainer
from pyloe.runtimes.base import RuntimeBundle


@dataclass
class BuildArtifact:
    target: TargetSpec
    output_path: Path
    format: str
    size: int
    checksum_sha256: str
    notes: list[str]


class TargetBackend(Protocol):
    name: str

    def supports(self, target: TargetSpec) -> bool:
        ...

    def build(self, spec: BuildSpec, target: TargetSpec, container: PloeContainer, runtime: RuntimeBundle, work_dir: Path) -> BuildArtifact:
        ...
