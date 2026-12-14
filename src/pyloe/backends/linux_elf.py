from __future__ import annotations

from pathlib import Path
import hashlib
import os
import shutil
import stat

from pyloe.config.schema import BuildSpec, TargetSpec
from pyloe.container.format import PloeContainer
from pyloe.runtimes.base import RuntimeBundle
from .base import BuildArtifact


BOOTSTRAP_SH = """#!/usr/bin/env sh
set -eu
DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PY="$DIR/runtime/bin/python3"
if [ ! -x "$PY" ]; then
  PY="$DIR/runtime/bin/python"
fi
if [ ! -x "$PY" ]; then
  echo "Bundled Python runtime not found. See runtime/RUNTIME_MISSING.txt" >&2
  exit 127
fi
exec "$PY" "$DIR/bootstrap.py" "$@"
"""


BOOTSTRAP_PY = r'''from __future__ import annotations
import hashlib, json, lzma, os, sys, struct
from pathlib import Path

MAGIC = b"PLOE1\x00\x00\x00"
HEADER = struct.Struct(">8sIQQI")

def _decompress(data, mode):
    if mode == "none": return data
    if mode == "lzma": return lzma.decompress(data)
    if mode == "zstd":
        import zstandard as zstd
        return zstd.ZstdDecompressor().decompress(data)
    raise RuntimeError(mode)

def load_container(path):
    data = Path(path).read_bytes()
    magic, version, manifest_off, payload_off, _flags = HEADER.unpack_from(data, 0)
    if magic != MAGIC: raise RuntimeError("bad container")
    msize, mcomp = struct.unpack_from(">QI", data, manifest_off)
    mblob = data[manifest_off+12:manifest_off+12+msize]
    manifest = json.loads(_decompress(mblob, "zstd" if mcomp==1 else "none"))
    payload = data[payload_off:]
    return manifest, payload

def extract(manifest, payload, out):
    out.mkdir(parents=True, exist_ok=True)
    for f in manifest["files"]:
        blob = payload[f["offset"]:f["offset"]+f["size"]]
        content = _decompress(blob, f["compression"])
        if hashlib.sha256(content).hexdigest() != f["sha256"]:
            raise RuntimeError(f"checksum mismatch: {f['arcname']}")
        p = out / f["arcname"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        if f.get("executable"):
            p.chmod(p.stat().st_mode | 0o111)

def main():
    root = Path(__file__).resolve().parent
    manifest, payload = load_container(root / "payload.ploe")
    work = root / "extracted"
    if not work.exists():
        extract(manifest, payload, work)
    entry = work / manifest["entry"]
    # handle compiled/obfuscated entries
    if not entry.exists():
        for cand in [str(entry)+".pyc", str(entry)+".pyc.enc", str(entry)+".enc"]:
            if Path(cand).exists():
                entry = Path(cand)
                break
    env = os.environ.copy()
    env["PYLOE_ROOT"] = str(root)
    env["PYLOE_EXTRACTED"] = str(work)
    if entry.suffix == ".enc":
        # deterrence-only decryption; key must match build
        key = (env.get("PYLOE_OBF_KEY") or "pyloe-default-deterrence-key").encode()
        data = entry.read_bytes()
        seed = hashlib.sha256(key + entry.name[:-4].encode()).digest()
        data = bytes(b ^ seed[i % len(seed)] for i,b in enumerate(data))
        entry = entry.with_suffix("")
        entry.write_bytes(data)
    if entry.suffix == ".pyc" and entry.read_bytes().startswith(b"PYOBC1"):
        import marshal, types
        code = marshal.loads(entry.read_bytes()[6:])
        mod = types.ModuleType("__main__")
        mod.__file__ = str(entry)
        sys.argv = [str(entry)] + sys.argv[1:]
        exec(code, mod.__dict__)
        return
    os.execvpe(sys.executable, [sys.executable, str(entry)] + sys.argv[1:], env)

if __name__ == "__main__":
    main()
'''


class LinuxElfBackend:
    name = "linux-elf"

    def supports(self, target: TargetSpec) -> bool:
        return target.os == "linux" and target.format.value == "elf"

    def build(self, spec: BuildSpec, target: TargetSpec, container: PloeContainer, runtime: RuntimeBundle, work_dir: Path) -> BuildArtifact:
        app_name = spec.resolved_name()
        out_dir = spec.output_dir / target.triple
        out_dir.mkdir(parents=True, exist_ok=True)
        bundle = out_dir / f"{app_name}"
        if bundle.exists():
            shutil.rmtree(bundle)
        bundle.mkdir(parents=True)
        # runtime
        runtime_dir = bundle / "runtime"
        if runtime.python_executable and runtime.python_executable.exists():
            (runtime_dir / "bin").mkdir(parents=True, exist_ok=True)
            shutil.copy2(runtime.python_executable, runtime_dir / "bin" / "python3")
        else:
            runtime_dir.mkdir(parents=True, exist_ok=True)
            (runtime_dir / "RUNTIME_MISSING.txt").write_text(runtime.metadata.get("reason", "missing runtime"), encoding="utf-8")
        # payload + bootstrap
        container.dump(bundle / "payload.ploe")
        (bundle / "bootstrap.py").write_text(BOOTSTRAP_PY, encoding="utf-8")
        launcher = bundle / app_name
        launcher.write_text(BOOTSTRAP_SH, encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        # onefile: create a .elf wrapper script with appended tar? For now create executable launcher in bundle and also copy as single-file shim when possible.
        onefile = out_dir / f"{app_name}.elf"
        if spec.onefile:
            # Self-extracting shell stub embedding tarball of bundle for host-compatible builds.
            tar_path = out_dir / f"{app_name}.tar"
            shutil.make_archive(str(tar_path.with_suffix("")), "tar", root_dir=out_dir, base_dir=bundle.name)
            stub = """#!/usr/bin/env sh
set -eu
TMP="${TMPDIR:-/tmp}/pyloe-__NAME__-$$"
mkdir -p "$TMP"
ARCHIVE_LINE=$(awk '/^__PYLOE_ARCHIVE__$/ {print NR + 1; exit 0; }' "$0")
tail -n +"$ARCHIVE_LINE" "$0" > "$TMP/bundle.tar"
tar -xf "$TMP/bundle.tar" -C "$TMP"
exec "$TMP/__BUNDLE__/__NAME__" "$@"
__PYLOE_ARCHIVE__
""".replace("__NAME__", app_name).replace("__BUNDLE__", bundle.name)
            with onefile.open("wb") as f:
                f.write(stub.encode("utf-8"))
                f.write(tar_path.read_bytes())
            onefile.chmod(onefile.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            tar_path.unlink(missing_ok=True)
            out_path = onefile
        else:
            out_path = launcher

        digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
        notes = ["Linux bundle generated."]
        if runtime.metadata.get("status") != "ok":
            notes.append(f"Runtime not provisioned for {target.triple}: {runtime.metadata.get('reason')}")
        return BuildArtifact(target=target, output_path=out_path, format="elf", size=out_path.stat().st_size, checksum_sha256=digest, notes=notes)
