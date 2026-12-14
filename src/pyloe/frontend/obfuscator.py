from __future__ import annotations

from dataclasses import dataclass
import base64
import hashlib
import marshal
import py_compile
import tempfile
from pathlib import Path

from pyloe.config.schema import ObfuscationLevel
from .collector import CollectedFile


@dataclass
class ObfuscationResult:
    files: list[CollectedFile]
    metadata: dict


class Obfuscator:
    def __init__(self, level: ObfuscationLevel, key: str | None = None):
        self.level = level
        self.key = (key or "pyloe-default-deterrence-key").encode("utf-8")

    def apply(self, files: list[CollectedFile]) -> ObfuscationResult:
        if self.level == ObfuscationLevel.NONE:
            return ObfuscationResult(files=files, metadata={"obfuscation": 0})
        out: list[CollectedFile] = []
        for f in files:
            if f.kind == "code" and f.arcname.endswith(".py"):
                out.append(self._transform_code(f))
            else:
                out.append(f)
        meta = {"obfuscation": int(self.level), "note": "Obfuscation is deterrence, not cryptographic protection."}
        if self.level >= ObfuscationLevel.ENCRYPTED:
            meta["encryption"] = "xor-sha256-stream"
        return ObfuscationResult(files=out, metadata=meta)

    def _transform_code(self, f: CollectedFile) -> CollectedFile:
        source = f.content
        if self.level >= ObfuscationLevel.BYTECODE:
            source = self._compile_to_pyc(source, f.arcname)
            arcname = f.arcname + "c" if not f.arcname.endswith(".pyc") else f.arcname
        else:
            arcname = f.arcname
        if self.level >= ObfuscationLevel.ENCRYPTED:
            source = self._xor_encrypt(source, arcname)
            arcname = arcname + ".enc"
        return CollectedFile(source_path=f.source_path, arcname=arcname, content=source, kind=f.kind, executable=False)

    def _compile_to_pyc(self, source: bytes, name: str) -> bytes:
        # marshal code object to a simple pyc-like payload; runtime bootstrap handles it
        code = compile(source.decode("utf-8"), name, "exec")
        data = marshal.dumps(code)
        # simple header: magic marker + marshal
        return b"PYOBC1" + data

    def _xor_encrypt(self, data: bytes, arcname: str) -> bytes:
        # deterrence-only stream xor derived from key+arcname
        seed = hashlib.sha256(self.key + arcname.encode("utf-8")).digest()
        out = bytearray(len(data))
        for i, b in enumerate(data):
            out[i] = b ^ seed[i % len(seed)]
        return bytes(out)
