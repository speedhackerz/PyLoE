from __future__ import annotations

from pathlib import Path
import threading

from rich.console import Console
from rich.prompt import Prompt, Confirm

from pyloe.config.schema import BuildSpec, TargetSpec, CompressionMode, ObfuscationLevel, IconSpec, MergeSpec
from pyloe.pipeline.builder import BuildPipeline

console = Console()


def app_main():
    console.print("[bold cyan]PyLOE TUI[/bold cyan] (wizard mode)")
    entry = Path(Prompt.ask("Entry Python file", default="app.py")).expanduser()
    targets_raw = Prompt.ask("Targets (comma-separated)", default="linux-x86_64-elf")
    targets = [TargetSpec.parse(t.strip()) for t in targets_raw.split(",") if t.strip()]
    output = Path(Prompt.ask("Output dir", default="dist"))
    name = Prompt.ask("App name", default=entry.stem)
    compression = CompressionMode(Prompt.ask("Compression", choices=["none", "zstd", "lzma"], default="zstd"))
    obf = int(Prompt.ask("Obfuscation 0-3", choices=["0", "1", "2", "3"], default="0"))
    jobs = int(Prompt.ask("Parallel jobs (0=auto multiplex)", default="0"))
    merge_target = Prompt.ask("Merge target binary (blank for none)", default="").strip()
    merge = None
    if merge_target:
        own = Confirm.ask("Do you OWN/have permission to modify this binary?", default=False)
        order = Prompt.ask("Merge order", choices=["payload_then_target", "target_then_payload"], default="payload_then_target")
        merge = MergeSpec(target_binary=Path(merge_target), i_own_this_binary=own, run_order=order)
    spec = BuildSpec(
        entry=entry, targets=targets, output_dir=output, name=name, compression=compression,
        obfuscation=ObfuscationLevel(obf), jobs=jobs, merge=merge, icon=IconSpec(),
    )
    console.print(f"Building {len(targets)} target(s) with jobs={spec.resolved_jobs()}...")
    report = BuildPipeline().build(spec)
    for r in report.results:
        status = "[green]OK[/green]" if r.success else "[red]FAIL[/red]"
        console.print(f"{status} {r.target} -> {r.output_path or r.error}")
    console.print(f"Report: {output / 'build-report.json'}")


if __name__ == "__main__":
    app_main()
