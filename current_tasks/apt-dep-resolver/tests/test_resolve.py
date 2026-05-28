# harbor-task apt-dep-resolver
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def resolve(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "a.json"
    dst = tmp_path / "a_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from aptdep import resolve as mod
        rc = mod.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def pkg(name, version, depends=None, conflicts=None, breaks=None, provides=None):
    return {
        "name": name,
        "version": version,
        "depends": list(depends or []),
        "conflicts": list(conflicts or []),
        "breaks": list(breaks or []),
        "provides": list(provides or []),
    }


def pack(packages, installed=None, request=None):
    return {
        "packages": list(packages),
        "installed": list(installed or []),
        "request": list(request or []),
    }


def install(name):
    return {"op": "install", "name": name}


def names_in_plan(out):
    return [p["name"] for p in out["plan"]]


def test_output_shape(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([], request=[]))
    assert set(out) == {"plan", "errors", "valid"}


def test_single_package_install(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([pkg("foo", "1.0")], request=[install("foo")]))
    assert names_in_plan(out) == ["foo"]


def test_dependency_with_version_constraint_forces_newer(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("libssl", "1.1.1"),
        pkg("libssl", "3.0.5"),
        pkg("myapp", "1.0", depends=["libssl (>= 3.0)"]),
    ], request=[install("myapp")]))
    versions = {p["name"]: p["version"] for p in out["plan"]}
    assert versions["libssl"] == "3.0.5"


def test_conflict_prevents_selection(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("a", "1.0", conflicts=["b"]),
        pkg("b", "1.0"),
        pkg("composite", "1.0", depends=["a", "b"]),
    ], request=[install("composite")]))
    assert any(e["kind"] == "unsatisfiable_dependency" for e in out["errors"])


def test_virtual_provides_satisfies_bare_dependency(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("openssl", "1.0", provides=["ssl"]),
        pkg("myapp", "1.0", depends=["ssl"]),
    ], request=[install("myapp")]))
    names = names_in_plan(out)
    assert "openssl" in names and "myapp" in names


def test_newest_version_picked_by_default(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("foo", "1.0"),
        pkg("foo", "2.5"),
        pkg("foo", "2.10"),  # 2.10 > 2.5 with integer-component comparison
    ], request=[install("foo")]))
    [p] = out["plan"]
    assert p["version"] == "2.10"


def test_circular_dependency_resolves(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("a", "1.0", depends=["b"]),
        pkg("b", "1.0", depends=["a"]),
    ], request=[install("a")]))
    assert set(names_in_plan(out)) == {"a", "b"}
    assert out["errors"] == []


def test_unsatisfiable_emits_error(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("foo", "1.0", depends=["nonexistent (>= 5)"]),
    ], request=[install("foo")]))
    assert any(e["kind"] == "unsatisfiable_dependency" for e in out["errors"])
    assert out["plan"] == []


def test_package_not_found_for_unknown_install(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([pkg("foo", "1.0")], request=[install("ghost")]))
    assert any(e["kind"] == "package_not_found" for e in out["errors"])


def test_plan_topologically_orders_dependencies_first(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("a", "1.0", depends=["b"]),
        pkg("b", "1.0", depends=["c"]),
        pkg("c", "1.0"),
    ], request=[install("a")]))
    names = names_in_plan(out)
    assert names.index("c") < names.index("b") < names.index("a")


def test_versioned_constraint_against_virtual_provider_fails(tmp_path: Path) -> None:
    out = resolve(tmp_path, pack([
        pkg("openssl", "1.0", provides=["ssl"]),
        pkg("myapp", "1.0", depends=["ssl (>= 1.0)"]),
    ], request=[install("myapp")]))
    # Virtual provider can't satisfy versioned constraint
    assert any(e["kind"] == "unsatisfiable_dependency" for e in out["errors"])
