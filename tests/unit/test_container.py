from pathlib import Path
from pyloe.container.format import PloeContainer, ContainerManifest


def test_container_roundtrip(tmp_path: Path):
    manifest = ContainerManifest(name="app", entry="app/main.py", format="elf", os="linux", arch="x86_64", compression="lzma")
    c = PloeContainer.build(manifest, [("app/main.py", b"print('hi')\n", "code", False), ("data/x.txt", b"hello", "data", False)])
    out = tmp_path / "payload.ploe"
    c.dump(out)
    loaded = PloeContainer.load(out)
    assert loaded.manifest.name == "app"
    assert loaded.extract_file("app/main.py") == b"print('hi')\n"
    assert loaded.extract_file("data/x.txt") == b"hello"
