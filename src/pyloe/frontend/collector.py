from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import sys
import compileall


@dataclass
class CollectedFile:
    source_path: Path | None
    arcname: str
    content: bytes
    kind: str  # code|data|stdlib|runtime|meta
    executable: bool = False


class Collector:
    def __init__(self, entry: Path, include_stdlib: bool = True, include_data: list[str] | None = None):
        self.entry = entry.resolve()
        self.project_root = self.entry.parent
        self.include_stdlib = include_stdlib
        self.include_data = include_data or []

    def collect(self) -> list[CollectedFile]:
        files: list[CollectedFile] = []
        files.extend(self._collect_project())
        files.extend(self._collect_data())
        if self.include_stdlib:
            files.extend(self._collect_stdlib())
        return files

    def _collect_project(self) -> list[CollectedFile]:
        out: list[CollectedFile] = []
        # collect entry and sibling .py files in project root by default; can be expanded by analyzer
        for p in self.project_root.rglob("*"):
            if p.is_dir():
                continue
            if "__pycache__" in p.parts or ".git" in p.parts:
                continue
            if p.suffix in {".pyc", ".pyo"}:
                continue
            rel = p.relative_to(self.project_root).as_posix()
            kind = "code" if p.suffix == ".py" else "data"
            out.append(CollectedFile(p, f"app/{rel}", p.read_bytes(), kind, os.access(p, os.X_OK)))
        # ensure entry exists
        if not any(c.source_path == self.entry for c in out):
            raise FileNotFoundError(f"Entry not found: {self.entry}")
        return out

    def _collect_data(self) -> list[CollectedFile]:
        out: list[CollectedFile] = []
        for pattern in self.include_data:
            for p in self.project_root.glob(pattern):
                if p.is_file():
                    rel = p.relative_to(self.project_root).as_posix()
                    out.append(CollectedFile(p, f"data/{rel}", p.read_bytes(), "data", os.access(p, os.X_OK)))
        return out

    def _collect_stdlib(self) -> list[CollectedFile]:
        out: list[CollectedFile] = []
        stdlib_dir = Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
        if not stdlib_dir.exists():
            # Windows layout
            stdlib_dir = Path(sys.base_prefix) / "Lib"
        if not stdlib_dir.exists():
            return out
        for p in stdlib_dir.rglob("*"):
            if not p.is_file():
                continue
            if "__pycache__" in p.parts or p.suffix in {".pyc", ".pyo"}:
                continue
            if p.suffix not in {".py", ".txt", ".json", ".pem", ".typed"} and "encodings" not in p.parts:
                # include non-py essentials cautiously; full stdlib means .py modules and package data
                if p.suffix not in {".py"}:
                    continue
            rel = p.relative_to(stdlib_dir).as_posix()
            out.append(CollectedFile(p, f"stdlib/{rel}", p.read_bytes(), "stdlib", False))
        return out
