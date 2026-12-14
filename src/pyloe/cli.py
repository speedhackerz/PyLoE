from __future__ import annotations

from pathlib import Path
from typing import Optional
import argparse
import json
import sys

from pyloe.config.schema import BuildSpec, TargetSpec, MergeSpec, IconSpec, CompressionMode, ObfuscationLevel, SUPPORTED_TARGETS
from pyloe.pipeline.builder import BuildPipeline

try:
    import typer
    from rich.console import Console
    from rich.table import Table
    HAS_TYPER = True
except Exception:
    typer = None  # type: ignore
    Console = None  # type: ignore
    Table = None  # type: ignore
    HAS_TYPER = False


def _print(msg: str) -> None:
    print(msg)


def _cmd_targets() -> int:
    if HAS_TYPER:
        console = Console()
        table = Table(title="PyLOE Supported Targets")
        table.add_column("OS")
        table.add_column("Arch")
        table.add_column("Format")
        table.add_column("Target")
        for os_name, arch, fmt in sorted(SUPPORTED_TARGETS):
            table.add_row(os_name, arch, fmt.value, f"{os_name}-{arch}-{fmt.value}")
        console.print(table)
    else:
        for os_name, arch, fmt in sorted(SUPPORTED_TARGETS):
            _print(f"{os_name}-{arch}-{fmt.value}")
    return 0


def _cmd_doctor() -> int:
    import shutil, platform
    checks = [
        ("python", sys.executable, True),
        ("platform", f"{platform.system()} {platform.machine()}", True),
        ("gradle", shutil.which("gradle") or "missing", bool(shutil.which("gradle"))),
        ("java", shutil.which("java") or "missing", bool(shutil.which("java"))),
        ("tar", shutil.which("tar") or "missing", bool(shutil.which("tar"))),
    ]
    try:
        import zstandard  # noqa
        checks.append(("zstandard", "installed", True))
    except Exception:
        checks.append(("zstandard", "missing (optional)", False))
    if HAS_TYPER:
        console = Console()
        table = Table(title="PyLOE Doctor")
        table.add_column("Check"); table.add_column("Status"); table.add_column("Detail")
        for name, detail, ok in checks:
            table.add_row(name, "OK" if ok else "WARN", str(detail))
        console.print(table)
    else:
        for name, detail, ok in checks:
            _print(f"{name}: {'OK' if ok else 'WARN'} - {detail}")
    return 0


def _build_from_args(args: argparse.Namespace) -> int:
    specs = [TargetSpec.parse(t) for t in args.target]
    merge = None
    if args.merge_target:
        merge = MergeSpec(target_binary=Path(args.merge_target), i_own_this_binary=args.i_own_this_binary, run_order=args.merge_order)
    spec = BuildSpec(
        entry=Path(args.entry),
        targets=specs,
        output_dir=Path(args.output),
        name=args.name,
        onefile=args.onefile,
        compression=CompressionMode(args.compression),
        obfuscation=ObfuscationLevel(args.obfuscation),
        include_stdlib=args.include_stdlib,
        include_data=list(args.include_data or []),
        hidden_imports=list(args.hidden_import or []),
        icon=IconSpec(path=Path(args.icon)) if args.icon else IconSpec(),
        merge=merge,
        jobs=args.jobs,
    )
    _print(f"PyLOE build entry={spec.entry} targets={len(specs)} jobs={spec.resolved_jobs()} (multiplexed)")
    report = BuildPipeline().build(spec)
    if HAS_TYPER:
        console = Console()
        table = Table(title="Build Results")
        table.add_column("Target"); table.add_column("Status"); table.add_column("Output"); table.add_column("Size"); table.add_column("Duration")
        for r in report.results:
            table.add_row(r.target, "OK" if r.success else "FAIL", r.output_path or "-", str(r.size or "-"), f"{r.duration_s:.2f}s")
        console.print(table)
    else:
        for r in report.results:
            _print(f"{r.target}: {'OK' if r.success else 'FAIL'} {r.output_path or r.error}")
    if not report.success:
        for r in report.results:
            if r.error:
                _print(f"ERROR {r.target}: {r.error}")
        return 1
    _print(f"Build report: {Path(args.output) / 'build-report.json'}")
    return 0


def _arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pyloe", description="PyLoaderOnEverything")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("targets")
    sub.add_parser("doctor")
    b = sub.add_parser("build")
    b.add_argument("--entry", "-e", required=True)
    b.add_argument("--target", "-t", action="append", required=True)
    b.add_argument("--output", "-o", default="dist")
    b.add_argument("--name")
    b.add_argument("--onefile", action="store_true", default=True)
    b.add_argument("--no-onefile", dest="onefile", action="store_false")
    b.add_argument("--compression", default="zstd", choices=["none", "zstd", "lzma"])
    b.add_argument("--obfuscation", type=int, default=0, choices=[0, 1, 2, 3])
    b.add_argument("--include-stdlib", action="store_true", default=True)
    b.add_argument("--no-include-stdlib", dest="include_stdlib", action="store_false")
    b.add_argument("--include-data", action="append", default=[])
    b.add_argument("--hidden-import", action="append", default=[])
    b.add_argument("--icon")
    b.add_argument("--jobs", "-j", type=int, default=0)
    b.add_argument("--merge-target")
    b.add_argument("--i-own-this-binary", action="store_true", default=False)
    b.add_argument("--merge-order", default="payload_then_target", choices=["payload_then_target", "target_then_payload"])
    b.add_argument("--config")
    return p


if HAS_TYPER:
    app = typer.Typer(add_completion=False, help="PyLoaderOnEverything - build self-contained Python bundles.")
    console = Console()

    @app.command("targets")
    def targets_cmd():
        """List supported target combinations."""
        raise SystemExit(_cmd_targets())

    @app.command("doctor")
    def doctor_cmd():
        """Check environment and common toolchains."""
        raise SystemExit(_cmd_doctor())

    @app.command("build")
    def build_cmd(
        entry: Path = typer.Option(..., "--entry", "-e"),
        target: list[str] = typer.Option(..., "--target", "-t"),
        output: Path = typer.Option(Path("dist"), "--output", "-o"),
        name: Optional[str] = typer.Option(None, "--name"),
        onefile: bool = typer.Option(True, "--onefile/--no-onefile"),
        compression: CompressionMode = typer.Option(CompressionMode.ZSTD, "--compression", case_sensitive=False),
        obfuscation: int = typer.Option(0, "--obfuscation", min=0, max=3),
        include_stdlib: bool = typer.Option(True, "--include-stdlib/--no-include-stdlib"),
        include_data: list[str] = typer.Option([], "--include-data"),
        hidden_import: list[str] = typer.Option([], "--hidden-import"),
        icon: Optional[Path] = typer.Option(None, "--icon"),
        jobs: int = typer.Option(0, "--jobs", "-j"),
        merge_target: Optional[Path] = typer.Option(None, "--merge-target"),
        i_own_this_binary: bool = typer.Option(False, "--i-own-this-binary"),
        merge_order: str = typer.Option("payload_then_target", "--merge-order"),
        config: Optional[Path] = typer.Option(None, "--config"),
    ):
        args = argparse.Namespace(
            entry=entry, target=target, output=output, name=name, onefile=onefile,
            compression=compression.value if hasattr(compression, "value") else compression,
            obfuscation=obfuscation, include_stdlib=include_stdlib, include_data=include_data,
            hidden_import=hidden_import, icon=icon, jobs=jobs, merge_target=merge_target,
            i_own_this_binary=i_own_this_binary, merge_order=merge_order, config=config,
        )
        raise SystemExit(_build_from_args(args))


def main(argv: list[str] | None = None) -> None:
    if HAS_TYPER and argv is None:
        app()
        return
    parser = _arg_parser()
    args = parser.parse_args(argv)
    if args.cmd == "targets":
        raise SystemExit(_cmd_targets())
    if args.cmd == "doctor":
        raise SystemExit(_cmd_doctor())
    if args.cmd == "build":
        raise SystemExit(_build_from_args(args))
    parser.print_help()
    raise SystemExit(2)


if __name__ == "__main__":
    main()
