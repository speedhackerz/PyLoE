from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any
import concurrent.futures
import hashlib
import json
import time

from pyloe.config.schema import BuildSpec, TargetSpec
from pyloe.container.format import ContainerManifest, PloeContainer
from pyloe.frontend.collector import Collector
from pyloe.frontend.obfuscator import Obfuscator
from pyloe.runtimes.cpython import HostCPythonProvider
from pyloe.backends import backend_for
from pyloe.merge.wrapper import MergeManager


@dataclass
class TargetBuildResult:
    target: str
    success: bool
    output_path: str | None = None
    checksum_sha256: str | None = None
    size: int | None = None
    notes: list[str] = field(default_factory=list)
    error: str | None = None
    duration_s: float = 0.0


@dataclass
class BuildReport:
    spec: dict
    results: list[TargetBuildResult]
    started_at: float
    finished_at: float
    jobs: int

    @property
    def success(self) -> bool:
        return all(r.success for r in self.results)

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec": self.spec,
            "results": [asdict(r) for r in self.results],
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "jobs": self.jobs,
            "success": self.success,
        }

    def write(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path


class BuildPipeline:
    def __init__(self, runtime_provider=None, cache_dir: str | Path | None = None):
        self.runtime_provider = runtime_provider or HostCPythonProvider()
        self.cache_dir = Path(cache_dir or Path.home() / ".cache" / "pyloe")

    def build(self, spec: BuildSpec) -> BuildReport:
        spec.validate()
        started = time.time()
        jobs = spec.resolved_jobs()
        # Collect and obfuscate once; per-target packaging can be multiplexed.
        collector = Collector(spec.entry, include_stdlib=spec.include_stdlib, include_data=spec.include_data)
        files = collector.collect()
        obf = Obfuscator(spec.obfuscation).apply(files)
        file_tuples = [(f.arcname, f.content, f.kind, f.executable) for f in obf.files]

        results: list[TargetBuildResult] = []
        max_workers = max(1, min(jobs, len(spec.targets)))
        # Multiplex target builds. This is the core multiplexing point.
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
            futs = {ex.submit(self._build_target, spec, t, file_tuples, obf.metadata): t for t in spec.targets}
            for fut in concurrent.futures.as_completed(futs):
                target = futs[fut]
                try:
                    results.append(fut.result())
                except Exception as e:
                    results.append(TargetBuildResult(target=target.triple, success=False, error=str(e)))
        # deterministic order by target triple
        results.sort(key=lambda r: r.target)
        finished = time.time()
        report = BuildReport(spec=spec.to_dict(), results=results, started_at=started, finished_at=finished, jobs=max_workers)
        report.write(Path(spec.output_dir) / "build-report.json")
        return report

    def _build_target(self, spec: BuildSpec, target: TargetSpec, file_tuples, obf_meta: dict) -> TargetBuildResult:
        t0 = time.time()
        try:
            manifest = ContainerManifest(
                name=spec.resolved_name(),
                entry=f"app/{spec.entry.name}",
                format=target.format.value,
                os=target.os,
                arch=target.arch,
                compression=spec.compression.value,
                obfuscation=int(spec.obfuscation),
                metadata={**spec.metadata, **obf_meta},
            )
            container = PloeContainer.build(manifest, file_tuples)
            runtime = self.runtime_provider.resolve(target, self.cache_dir)
            backend = backend_for(target)
            work_dir = Path(spec.output_dir) / ".work" / target.triple
            work_dir.mkdir(parents=True, exist_ok=True)
            artifact = backend.build(spec, target, container, runtime, work_dir)
            notes = list(artifact.notes)
            out_path = artifact.output_path
            checksum = artifact.checksum_sha256
            size = artifact.size
            if spec.merge:
                merge_result = MergeManager().apply(out_path, spec.merge, Path(spec.output_dir) / target.triple / "merged")
                notes.extend(merge_result.notes)
                out_path = merge_result.output_path
                checksum = merge_result.checksum_sha256
                size = out_path.stat().st_size if out_path.exists() else size
            return TargetBuildResult(
                target=target.triple,
                success=True,
                output_path=str(out_path),
                checksum_sha256=checksum,
                size=size,
                notes=notes,
                duration_s=time.time() - t0,
            )
        except Exception as e:
            return TargetBuildResult(target=target.triple, success=False, error=str(e), duration_s=time.time() - t0)
