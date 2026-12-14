from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import BinaryIO
import hashlib
import io
import json
import lzma
import struct

MAGIC = b"PLOE1\x00\x00\x00"
VERSION = 1
HEADER_STRUCT = struct.Struct(">8sIQQI")  # magic, version, manifest_off, payload_off, flags


def _compress(data: bytes, mode: str) -> bytes:
    if mode == "none":
        return data
    if mode == "lzma":
        return lzma.compress(data, preset=6)
    if mode == "zstd":
        try:
            import zstandard as zstd
        except Exception as e:
            raise RuntimeError("zstandard package is required for zstd compression") from e
        return zstd.ZstdCompressor(level=10).compress(data)
    raise ValueError(f"Unknown compression mode: {mode}")


def _decompress(data: bytes, mode: str) -> bytes:
    if mode == "none":
        return data
    if mode == "lzma":
        return lzma.decompress(data)
    if mode == "zstd":
        try:
            import zstandard as zstd
        except Exception as e:
            raise RuntimeError("zstandard package is required for zstd compression") from e
        return zstd.ZstdDecompressor().decompress(data)
    raise ValueError(f"Unknown compression mode: {mode}")


@dataclass
class ContainerFile:
    arcname: str
    offset: int
    size: int  # compressed size in payload
    original_size: int
    sha256: str
    compression: str = "zstd"
    executable: bool = False
    kind: str = "data"  # data|code|stdlib|runtime|meta


@dataclass
class ContainerManifest:
    name: str
    entry: str
    format: str
    os: str
    arch: str
    python_version: str | None = None
    compression: str = "zstd"
    obfuscation: int = 0
    files: list[ContainerFile] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def to_bytes(self) -> bytes:
        return json.dumps(asdict(self), separators=(",", ":"), sort_keys=True).encode("utf-8")

    @classmethod
    def from_bytes(cls, data: bytes) -> "ContainerManifest":
        obj = json.loads(data.decode("utf-8"))
        obj["files"] = [ContainerFile(**f) for f in obj.get("files", [])]
        return cls(**obj)


class PloeContainer:
    def __init__(self, manifest: ContainerManifest, payload: bytes):
        self.manifest = manifest
        self.payload = payload

    @classmethod
    def build(cls, manifest: ContainerManifest, files: list[tuple[str, bytes, str, bool]]) -> "PloeContainer":
        # files: (arcname, content, kind, executable)
        payload = io.BytesIO()
        mfiles: list[ContainerFile] = []
        for arcname, content, kind, executable in files:
            comp = manifest.compression
            packed = _compress(content, comp)
            offset = payload.tell()
            payload.write(packed)
            digest = hashlib.sha256(content).hexdigest()
            mfiles.append(
                ContainerFile(
                    arcname=arcname.replace("\\", "/"),
                    offset=offset,
                    size=len(packed),
                    original_size=len(content),
                    sha256=digest,
                    compression=comp,
                    executable=executable,
                    kind=kind,
                )
            )
        manifest.files = mfiles
        return cls(manifest=manifest, payload=payload.getvalue())

    def dump(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        manifest_bytes = _compress(self.manifest.to_bytes(), "zstd")
        manifest_off = HEADER_STRUCT.size
        payload_off = manifest_off + 12 + len(manifest_bytes)
        flags = 0
        with path.open("wb") as f:
            f.write(HEADER_STRUCT.pack(MAGIC, VERSION, manifest_off, payload_off, flags))
            f.write(struct.pack(">QI", len(manifest_bytes), 1))  # manifest size, manifest compression=zstd(1)
            f.write(manifest_bytes)
            f.write(self.payload)
        return path

    @classmethod
    def load(cls, path: str | Path) -> "PloeContainer":
        path = Path(path)
        data = path.read_bytes()
        magic, version, manifest_off, payload_off, _flags = HEADER_STRUCT.unpack_from(data, 0)
        if magic != MAGIC:
            raise ValueError("Not a PLOE container")
        if version != VERSION:
            raise ValueError(f"Unsupported PLOE version {version}")
        msize, mcomp = struct.unpack_from(">QI", data, manifest_off)
        mstart = manifest_off + 12
        mblob = data[mstart : mstart + msize]
        comp_name = "zstd" if mcomp == 1 else "none"
        manifest = ContainerManifest.from_bytes(_decompress(mblob, comp_name))
        payload = data[payload_off:]
        return cls(manifest=manifest, payload=payload)

    def extract_file(self, arcname: str) -> bytes:
        target = arcname.replace("\\", "/")
        for f in self.manifest.files:
            if f.arcname == target:
                blob = self.payload[f.offset : f.offset + f.size]
                content = _decompress(blob, f.compression)
                if hashlib.sha256(content).hexdigest() != f.sha256:
                    raise ValueError(f"Checksum mismatch for {arcname}")
                return content
        raise FileNotFoundError(arcname)
