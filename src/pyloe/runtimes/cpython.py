from __future__ import annotations

from pathlib import Path
import platform
import shutil
import sys

from pyloe.config.schema import TargetSpec
from .base import RuntimeBundle


class HostCPythonProvider:
    """Uses the host CPython installation as a runtime source.

    This is practical for same-OS/same-arch builds and as a development fallback.
    Cross-target builds should use pinned prebuilt runtime artifacts.
    """

    name = "host-cpython"

    def resolve(self, target: TargetSpec, cache_dir: Path) -> RuntimeBundle:
        host_os = platform.system().lower()
        host_os = "macos" if host_os == "darwin" else host_os
        host_arch = platform.machine().lower()
        host_arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "arm64", "arm64": "arm64", "i386": "x86_32", "i686": "x86_32"}.get(host_arch, host_arch)
        if (target.os, target.arch) != (host_os, host_arch):
            # Create a placeholder bundle descriptor; real cross builds need prebuilt runtimes.
            root = cache_dir / "runtimes" / target.triple
            root.mkdir(parents=True, exist_ok=True)
            marker = root / "RUNTIME_MISSING.txt"
            marker.write_text(
                "Cross-target runtime not provisioned.\n"
                f"Requested: {target.triple}\nHost: {host_os}-{host_arch}\n"
                "Provide a pinned prebuilt CPython runtime in cache or configure python_runtime.\n",
                encoding="utf-8",
            )
            return RuntimeBundle(
                target=target,
                root=root,
                python_executable=None,
                stdlib_path=None,
                lib_paths=[],
                version=platform.python_version(),
                metadata={"status": "missing", "reason": "cross-target runtime not provisioned", "host": f"{host_os}-{host_arch}"},
            )

        root = cache_dir / "runtimes" / target.triple
        if root.exists():
            shutil.rmtree(root)
        (root / "bin").mkdir(parents=True, exist_ok=True)
        exe = Path(sys.executable)
        stdlib = Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
        if not stdlib.exists():
            stdlib = Path(sys.base_prefix) / "Lib"
        py_out = root / "bin" / exe.name
        try:
            shutil.copy2(exe, py_out)
        except Exception:
            py_out = exe
        lib_paths = []
        lib_dir = Path(sys.base_prefix) / "lib"
        if lib_dir.exists():
            lib_paths.append(lib_dir)
        return RuntimeBundle(
            target=target,
            root=root,
            python_executable=py_out,
            stdlib_path=stdlib if stdlib.exists() else None,
            lib_paths=lib_paths,
            version=platform.python_version(),
            metadata={"status": "ok", "provider": self.name},
        )
