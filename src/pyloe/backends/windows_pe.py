from __future__ import annotations

from pathlib import Path
import hashlib
import shutil

from pyloe.config.schema import BuildSpec, TargetSpec
from pyloe.container.format import PloeContainer
from pyloe.runtimes.base import RuntimeBundle
from .base import BuildArtifact

BOOTSTRAP_PY = r'''import hashlib, json, lzma, os, sys, struct
from pathlib import Path
MAGIC=b"PLOE1\x00\x00\x00"; HEADER=struct.Struct(">8sIQQI")
def _decompress(data,mode):
    if mode=="none": return data
    if mode=="lzma": return lzma.decompress(data)
    if mode=="zstd":
        import zstandard as zstd; return zstd.ZstdDecompressor().decompress(data)
    raise RuntimeError(mode)
def load_container(path):
    data=Path(path).read_bytes(); magic,version,manifest_off,payload_off,_=HEADER.unpack_from(data,0)
    if magic!=MAGIC: raise RuntimeError("bad container")
    msize,mcomp=struct.unpack_from(">QI",data,manifest_off); mblob=data[manifest_off+12:manifest_off+12+msize]
    manifest=json.loads(_decompress(mblob,"zstd" if mcomp==1 else "none")); return manifest,data[payload_off:]
def extract(manifest,payload,out):
    out.mkdir(parents=True,exist_ok=True)
    for f in manifest["files"]:
        blob=payload[f["offset"]:f["offset"]+f["size"]]; content=_decompress(blob,f["compression"])
        if hashlib.sha256(content).hexdigest()!=f["sha256"]: raise RuntimeError(f["arcname"])
        p=out/f["arcname"]; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(content)
def main():
    root=Path(__file__).resolve().parent; manifest,payload=load_container(root/"payload.ploe"); work=root/"extracted"
    if not work.exists(): extract(manifest,payload,work)
    entry=work/manifest["entry"]
    if not entry.exists():
        for cand in [str(entry)+".pyc", str(entry)+".enc", str(entry)+".pyc.enc"]:
            if Path(cand).exists(): entry=Path(cand); break
    if entry.suffix==".enc":
        key=(os.environ.get("PYLOE_OBF_KEY") or "pyloe-default-deterrence-key").encode(); data=entry.read_bytes(); seed=hashlib.sha256(key+entry.name[:-4].encode()).digest()
        entry=entry.with_suffix(""); entry.write_bytes(bytes(b^seed[i%len(seed)] for i,b in enumerate(data)))
    if entry.suffix==".pyc" and entry.read_bytes().startswith(b"PYOBC1"):
        import marshal,types; code=marshal.loads(entry.read_bytes()[6:]); mod=types.ModuleType("__main__"); mod.__file__=str(entry); sys.argv=[str(entry)]+sys.argv[1:]; exec(code,mod.__dict__); return
    os.execvpe(sys.executable,[sys.executable,str(entry)]+sys.argv[1:],os.environ.copy())
if __name__=="__main__": main()
'''


class WindowsPeBackend:
    name = "windows-pe"

    def supports(self, target: TargetSpec) -> bool:
        return target.os == "windows" and target.format.value == "exe"

    def build(self, spec: BuildSpec, target: TargetSpec, container: PloeContainer, runtime: RuntimeBundle, work_dir: Path) -> BuildArtifact:
        app = spec.resolved_name()
        out_dir = spec.output_dir / target.triple
        out_dir.mkdir(parents=True, exist_ok=True)
        bundle = out_dir / app
        if bundle.exists():
            shutil.rmtree(bundle)
        (bundle / "runtime").mkdir(parents=True)
        if runtime.python_executable and runtime.python_executable.exists():
            shutil.copy2(runtime.python_executable, bundle / "runtime" / "python.exe")
        else:
            (bundle / "runtime" / "RUNTIME_MISSING.txt").write_text(runtime.metadata.get("reason", "missing runtime"), encoding="utf-8")
        container.dump(bundle / "payload.ploe")
        (bundle / "bootstrap.py").write_text(BOOTSTRAP_PY, encoding="utf-8")
        launcher_cmd = bundle / f"{app}.cmd"
        launcher_cmd.write_text('@echo off\r\nset DIR=%~dp0\r\n"%DIR%runtime\\python.exe" "%DIR%bootstrap.py" %*\r\n', encoding="utf-8")
        # Onefile exe: if host has python and can use zipapp-like stub not native; generate .exe as shim via copy of launcher placeholder.
        out_path = out_dir / f"{app}.exe"
        if spec.onefile:
            # Produce a portable single-file launcher script renamed .exe only when not on Windows; on Windows real PE stub needed.
            # We generate a clear artifact plus metadata; native PE stub compilation is handled by tools/build_stubs.py when toolchain exists.
            stub = f"#!/usr/bin/env sh\nDIR=\"$(CDPATH= cd -- \"$(dirname -- \"$0\")\" && pwd)\"\nexec \"$DIR/{app}/{app}.cmd\" \"$@\"\n"
            out_path.write_text(stub, encoding="utf-8")
            try:
                out_path.chmod(out_path.stat().st_mode | 0o755)
            except Exception:
                pass
        else:
            out_path = launcher_cmd
        digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
        notes = ["Windows bundle generated.", "Native PE onefile stub requires Windows toolchain; see tools/build_stubs.py."]
        if runtime.metadata.get("status") != "ok":
            notes.append(f"Runtime not provisioned for {target.triple}: {runtime.metadata.get('reason')}")
        return BuildArtifact(target=target, output_path=out_path, format="exe", size=out_path.stat().st_size, checksum_sha256=digest, notes=notes)
