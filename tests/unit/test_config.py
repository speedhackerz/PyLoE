from pathlib import Path
from pyloe.config.schema import TargetSpec, BuildSpec, MergeSpec, CompressionMode, ObfuscationLevel


def test_target_parse_alias():
    t = TargetSpec.parse("linux-aarch64-elf")
    assert t.os == "linux"
    assert t.arch == "arm64"
    assert t.format.value == "elf"


def test_merge_guardrail():
    m = MergeSpec(target_binary=Path("/bin/ls"), i_own_this_binary=False)
    try:
        m.validate()
        assert False, "should have raised"
    except ValueError as e:
        assert "ownership confirmation" in str(e)


def test_build_spec_jobs():
    spec = BuildSpec(entry=Path("app.py"), targets=[TargetSpec.parse("linux-x86_64")], jobs=4)
    spec.validate()
    assert spec.resolved_jobs() == 4
