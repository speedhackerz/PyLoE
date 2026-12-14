from __future__ import annotations

from pathlib import Path
import hashlib
import plistlib
import shutil

from pyloe.config.schema import BuildSpec, TargetSpec
from pyloe.container.format import PloeContainer
from pyloe.runtimes.base import RuntimeBundle
from .base import BuildArtifact


class MacosBackend:
    name = "macos"

    def supports(self, target: TargetSpec) -> bool:
        return target.os == "macos" and target.format.value in {"macho", "app"}

    def build(self, spec: BuildSpec, target: TargetSpec, container: PloeContainer, runtime: RuntimeBundle, work_dir: Path) -> BuildArtifact:
        app = spec.resolved_name()
        out_dir = spec.output_dir / target.triple
        out_dir.mkdir(parents=True, exist_ok=True)
        app_bundle = out_dir / f"{app}.app"
        contents = app_bundle / "Contents"
        macos_dir = contents / "MacOS"
        resources = contents / "Resources"
        if app_bundle.exists():
            shutil.rmtree(app_bundle)
        macos_dir.mkdir(parents=True)
        resources.mkdir(parents=True)
        container.dump(resources / "payload.ploe")
        (resources / "bootstrap.py").write_text(_bootstrap_py(), encoding="utf-8")
        # runtime
        rt_dir = resources / "runtime"
        rt_dir.mkdir(parents=True, exist_ok=True)
        if runtime.python_executable and runtime.python_executable.exists():
            (rt_dir / "bin").mkdir(parents=True, exist_ok=True)
            shutil.copy2(runtime.python_executable, rt_dir / "bin" / "python3")
        else:
            (rt_dir / "RUNTIME_MISSING.txt").write_text(runtime.metadata.get("reason", "missing runtime"), encoding="utf-8")
        launcher = macos_dir / app
        launcher.write_text("""#!/usr/bin/env sh
set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
RES="$DIR/../Resources"
PY="$RES/runtime/bin/python3"
[ -x "$PY" ] || PY="$RES/runtime/bin/python"
exec "$PY" "$RES/bootstrap.py" "$@"
""", encoding="utf-8")
        launcher.chmod(0o755)
        plist = {
            "CFBundleName": app,
            "CFBundleDisplayName": app,
            "CFBundleIdentifier": f"com.pyloe.{app.lower().replace('-', '_')}",
            "CFBundleExecutable": app,
            "CFBundlePackageType": "APPL",
            "CFBundleVersion": "0.1.0",
            "CFBundleShortVersionString": "0.1.0",
        }
        if spec.icon.path:
            icon = Path(spec.icon.path)
            if icon.exists():
                shutil.copy2(icon, resources / icon.name)
                plist["CFBundleIconFile"] = icon.name
        with (contents / "Info.plist").open("wb") as f:
            plistlib.dump(plist, f)
        out_path = app_bundle
        # for macho onefile, emit a symlink-like shim script outside app
        if target.format.value == "macho" and spec.onefile:
            shim = out_dir / app
            shim.write_text(f"#!/usr/bin/env sh\nDIR=\"$(cd \"$(dirname \"$0\")\" && pwd)\"\nexec \"$DIR/{app}.app/Contents/MacOS/{app}\" \"$@\"\n", encoding="utf-8")
            shim.chmod(0o755)
            out_path = shim
        digest = hashlib.sha256(out_path.read_bytes() if out_path.is_file() else b"app-bundle").hexdigest()
        notes = ["macOS app bundle generated.", "Codesign/notarization required for distribution on modern macOS."]
        if runtime.metadata.get("status") != "ok":
            notes.append(f"Runtime not provisioned for {target.triple}: {runtime.metadata.get('reason')}")
        return BuildArtifact(target=target, output_path=out_path, format=target.format.value, size=_path_size(out_path), checksum_sha256=digest, notes=notes)


def _path_size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def _bootstrap_py() -> str:
    return r'''import hashlib, json, lzma, os, sys, struct
from pathlib import Path
MAGIC=b"PLOE1\x00\x00\x00"; HEADER=struct.Struct(">8sIQQI")
def _decompress(data,mode):
    if mode=="none": return data
    if mode=="lzma": return lzma.decompress(data)
    if mode=="zstd":
        import zstandard as zstd; return zstd.ZstdDecompressor().decompress(data)
    raise RuntimeError(mode)
data=(Path(__file__).resolve().parent/"payload.ploe").read_bytes(); magic,version,manifest_off,payload_off,_=HEADER.unpack_from(data,0)
msize,mcomp=struct.unpack_from(">QI",data,manifest_off); manifest=json.loads(_decompress(data[manifest_off+12:manifest_off+12+msize],"zstd" if mcomp==1 else "none")); payload=data[payload_off:]
work=Path(__file__).resolve().parent/"extracted"
if not work.exists():
    work.mkdir(parents=True,exist_ok=True)
    for f in manifest["files"]:
        blob=payload[f["offset"]:f["offset"]+f["size"]]; content=_decompress(blob,f["compression"])
        if hashlib.sha256(content).hexdigest()!=f["sha256"]: raise RuntimeError(f["arcname"])
        p=work/f["arcname"]; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(content)
entry=work/manifest["entry"]
if not entry.exists():
    for cand in [str(entry)+".pyc", str(entry)+".enc", str(entry)+".pyc.enc"]:
        if Path(cand).exists(): entry=Path(cand); break
if entry.suffix==".enc":
    key=(os.environ.get("PYLOE_OBF_KEY") or "pyloe-default-deterrence-key").encode(); d=entry.read_bytes(); seed=hashlib.sha256(key+entry.name[:-4].encode()).digest(); entry=entry.with_suffix(""); entry.write_bytes(bytes(b^seed[i%len(seed)] for i,b in enumerate(d)))
if entry.suffix==".pyc" and entry.read_bytes().startswith(b"PYOBC1"):
    import marshal,types; code=marshal.loads(entry.read_bytes()[6:]); mod=types.ModuleType("__main__"); mod.__file__=str(entry); sys.argv=[str(entry)]+sys.argv[1:]; exec(code,mod.__dict__)
else:
    os.execvpe(sys.executable,[sys.executable,str(entry)]+sys.argv[1:],os.environ.copy())
'''
