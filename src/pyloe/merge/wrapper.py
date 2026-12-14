from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import shutil

from pyloe.config.schema import MergeSpec


@dataclass
class MergeResult:
    output_path: Path
    checksum_sha256: str
    notes: list[str]


class MergeManager:
    """Owned-binary wrapper/merge.

    Guardrails:
    - Requires explicit ownership confirmation (enforced by schema).
    - Does not stealth-patch or infect unrelated binaries.
    - Default mode is wrapper: produces a new artifact that chains payload and target.
    """

    def apply(self, payload_artifact: Path, merge: MergeSpec, output_dir: Path) -> MergeResult:
        merge.validate()
        target = merge.target_binary.resolve()
        if not target.exists():
            raise FileNotFoundError(f"Merge target not found: {target}")
        output_dir.mkdir(parents=True, exist_ok=True)
        notes = [
            "Merge performed in owned-binary wrapper mode.",
            "Ensure you own or have explicit permission to modify/distribute the target binary.",
        ]

        if merge.mode == "append":
            notes.append("Append mode is backend/format sensitive; using wrapper fallback for safety.")
        out = output_dir / f"{payload_artifact.stem}-merged-{target.name}"
        # Wrapper strategy: create a directory bundle with manifest and launcher script.
        bundle = output_dir / f"{payload_artifact.stem}-merged-bundle"
        if bundle.exists():
            shutil.rmtree(bundle)
        bundle.mkdir(parents=True)
        shutil.copy2(payload_artifact, bundle / payload_artifact.name)
        shutil.copy2(target, bundle / target.name)
        chain = bundle / "chain.json"
        chain.write_text(
            '{"run_order":"%s","payload":"%s","target":"%s"}' % (merge.run_order, payload_artifact.name, target.name),
            encoding="utf-8",
        )
        launcher = bundle / ("run.sh" if target.suffix != ".exe" else "run.cmd")
        if launcher.suffix == ".sh":
            if merge.run_order == "payload_then_target":
                body = f"""#!/usr/bin/env sh
set -eu
DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
"$DIR/{payload_artifact.name}" "$@"
exec "$DIR/{target.name}" "$@"
"""
            else:
                body = f"""#!/usr/bin/env sh
set -eu
DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
"$DIR/{target.name}" "$@"
exec "$DIR/{payload_artifact.name}" "$@"
"""
            launcher.write_text(body, encoding="utf-8")
            launcher.chmod(0o755)
        else:
            if merge.run_order == "payload_then_target":
                body = f'@echo off\r\nset DIR=%~dp0\r\n"%DIR%{payload_artifact.name}" %*\r\n"%DIR%{target.name}" %*\r\n'
            else:
                body = f'@echo off\r\nset DIR=%~dp0\r\n"%DIR%{target.name}" %*\r\n"%DIR%{payload_artifact.name}" %*\r\n'
            launcher.write_text(body, encoding="utf-8")
        # also create a single-file archive wrapper for convenience
        shutil.make_archive(str(out), "zip", root_dir=bundle)
        zip_path = out.with_suffix(".zip")
        digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        notes.append(f"Created merge bundle: {bundle}")
        notes.append(f"Created merge archive: {zip_path}")
        return MergeResult(output_path=zip_path, checksum_sha256=digest, notes=notes)
