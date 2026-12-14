from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any
import platform
import re


class CompressionMode(str, Enum):
    NONE = "none"
    ZSTD = "zstd"
    LZMA = "lzma"


class ObfuscationLevel(int, Enum):
    NONE = 0
    BYTECODE = 1  # compile to pyc, strip debug
    ENCRYPTED = 2  # bytecode + payload encryption (deterrence)
    NATIVE = 3  # optional native compilation for selected modules


class OutputFormat(str, Enum):
    ELF = "elf"
    EXE = "exe"
    MACHO = "macho"
    APP = "app"
    APK = "apk"


ARCH_ALIASES = {
    "x64": "x86_64",
    "amd64": "x86_64",
    "x86-64": "x86_64",
    "x86": "x86_32",
    "i386": "x86_32",
    "i686": "x86_32",
    "x86-32": "x86_32",
    "arm64": "arm64",
    "aarch64": "arm64",
    "aarch": "arm64",
    "armv8": "arm64",
    "arm32": "arm32",
    "armv7": "arm32",
    "armeabi-v7a": "arm32",
    "arm64-v8a": "arm64",
}

OS_ALIASES = {
    "linux": "linux",
    "windows": "windows",
    "win": "windows",
    "win32": "windows",
    "macos": "macos",
    "darwin": "macos",
    "osx": "macos",
    "android": "android",
}

FORMAT_BY_OS = {
    "linux": OutputFormat.ELF,
    "windows": OutputFormat.EXE,
    "macos": OutputFormat.MACHO,
    "android": OutputFormat.APK,
}

SUPPORTED_TARGETS = {
    ("linux", "x86_64", OutputFormat.ELF),
    ("linux", "x86_32", OutputFormat.ELF),
    ("linux", "arm64", OutputFormat.ELF),
    ("linux", "arm32", OutputFormat.ELF),
    ("windows", "x86_64", OutputFormat.EXE),
    ("windows", "x86_32", OutputFormat.EXE),
    ("windows", "arm64", OutputFormat.EXE),
    ("macos", "x86_64", OutputFormat.MACHO),
    ("macos", "arm64", OutputFormat.MACHO),
    ("macos", "x86_64", OutputFormat.APP),
    ("macos", "arm64", OutputFormat.APP),
    ("android", "arm64", OutputFormat.APK),
    ("android", "arm32", OutputFormat.APK),
    ("android", "x86_64", OutputFormat.APK),
    ("android", "x86_32", OutputFormat.APK),
}


@dataclass
class TargetSpec:
    os: str
    arch: str
    format: OutputFormat

    @classmethod
    def parse(cls, value: str) -> "TargetSpec":
        # accepts forms: linux-x86_64, linux-x86_64-elf, windows-arm64-exe, android-arm64-apk
        raw = value.strip().lower().replace("_", "-")
        parts = [p for p in raw.split("-") if p]
        if len(parts) < 2:
            raise ValueError(f"Invalid target '{value}'. Expected os-arch[-format]")
        os_name = OS_ALIASES.get(parts[0], parts[0])
        # format may be last
        fmt = None
        if parts[-1] in {f.value for f in OutputFormat}:
            fmt = OutputFormat(parts[-1])
            arch_parts = parts[1:-1]
        else:
            arch_parts = parts[1:]
        arch_raw = "-".join(arch_parts)
        arch = ARCH_ALIASES.get(arch_raw, ARCH_ALIASES.get(arch_raw.replace("-", ""), arch_raw.replace("-", "_")))
        arch = ARCH_ALIASES.get(arch, arch)
        if fmt is None:
            fmt = FORMAT_BY_OS.get(os_name)
        if fmt is None:
            raise ValueError(f"Cannot infer format for target '{value}'")
        spec = cls(os=os_name, arch=arch, format=fmt)
        spec.validate()
        return spec

    def validate(self) -> None:
        if self.os not in OS_ALIASES.values():
            raise ValueError(f"Unsupported OS: {self.os}")
        if self.arch not in {"x86_64", "x86_32", "arm64", "arm32"}:
            raise ValueError(f"Unsupported arch: {self.arch}")
        if (self.os, self.arch, self.format) not in SUPPORTED_TARGETS:
            raise ValueError(f"Unsupported target combination: {self.os}-{self.arch}-{self.format.value}")

    @property
    def triple(self) -> str:
        return f"{self.os}-{self.arch}-{self.format.value}"


@dataclass
class MergeSpec:
    target_binary: Path
    i_own_this_binary: bool = False
    mode: str = "wrapper"  # wrapper|append (backend-dependent)
    run_order: str = "payload_then_target"  # payload_then_target|target_then_payload
    backup: bool = True

    def validate(self) -> None:
        if not self.i_own_this_binary:
            raise ValueError(
                "Binary merge requires explicit ownership confirmation: set --i-own-this-binary / i_own_this_binary=true. "
                "This feature is only for binaries you own or have permission to modify."
            )
        if self.mode not in {"wrapper", "append"}:
            raise ValueError("merge.mode must be 'wrapper' or 'append'")
        if self.run_order not in {"payload_then_target", "target_then_payload"}:
            raise ValueError("merge.run_order must be 'payload_then_target' or 'target_then_payload'")
        if not self.target_binary:
            raise ValueError("merge.target_binary is required")


@dataclass
class IconSpec:
    path: Path | None = None
    adaptive_background: str | None = None  # Android adaptive icon


@dataclass
class BuildSpec:
    entry: Path
    targets: list[TargetSpec]
    output_dir: Path = Path("dist")
    name: str | None = None
    format_override: OutputFormat | None = None
    onefile: bool = True
    compression: CompressionMode = CompressionMode.ZSTD
    obfuscation: ObfuscationLevel = ObfuscationLevel.NONE
    include_stdlib: bool = True
    include_packages: list[str] = field(default_factory=list)
    include_data: list[str] = field(default_factory=list)
    hidden_imports: list[str] = field(default_factory=list)
    icon: IconSpec = field(default_factory=IconSpec)
    merge: MergeSpec | None = None
    jobs: int = 0  # 0 = auto
    python_runtime: str | None = None  # path or provider id
    env: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.entry:
            raise ValueError("entry is required")
        if not self.targets:
            raise ValueError("at least one target is required")
        for t in self.targets:
            t.validate()
        if self.jobs < 0:
            raise ValueError("jobs must be >= 0")
        if self.merge:
            self.merge.validate()
        name = self.resolved_name()
        if not re.match(r"^[A-Za-z0-9._-]+$", name):
            raise ValueError(f"Invalid output name '{name}'")

    def resolved_name(self) -> str:
        if self.name:
            return self.name
        return self.entry.stem or "pyloe-app"

    def resolved_jobs(self) -> int:
        if self.jobs and self.jobs > 0:
            return self.jobs
        cpu = platform.os.cpu_count() or 1  # py3.13 has os.cpu_count; fallback below
        try:
            import os
            cpu = os.cpu_count() or cpu
        except Exception:
            pass
        return max(1, min(16, cpu))

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["entry"] = str(self.entry)
        d["output_dir"] = str(self.output_dir)
        d["targets"] = [{"os": t.os, "arch": t.arch, "format": t.format.value} for t in self.targets]
        d["compression"] = self.compression.value
        d["obfuscation"] = int(self.obfuscation)
        d["format_override"] = self.format_override.value if self.format_override else None
        if self.icon.path:
            d["icon"]["path"] = str(self.icon.path)
        if self.merge:
            d["merge"]["target_binary"] = str(self.merge.target_binary)
        return d
