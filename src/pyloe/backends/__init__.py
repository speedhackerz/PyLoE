from .base import BuildArtifact, TargetBackend
from .linux_elf import LinuxElfBackend
from .windows_pe import WindowsPeBackend
from .macos_macho import MacosBackend
from .android_apk import AndroidApkBackend


def all_backends() -> list[TargetBackend]:
    return [LinuxElfBackend(), WindowsPeBackend(), MacosBackend(), AndroidApkBackend()]


def backend_for(target):
    for b in all_backends():
        if b.supports(target):
            return b
    raise ValueError(f"No backend for target {target}")
